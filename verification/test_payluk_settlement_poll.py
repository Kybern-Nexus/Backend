"""Budgeted canonical monitoring catches changed escrows without a webhook."""
# ruff: noqa: F401
import asyncio
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, delete, func
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt, WorkReplayAudit, utcnow
from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll as Poll
from api.infrastructure.payluk_settlement_poll import sweep, process_event, accept_event, EVENT
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_settlement_guard import ensure_no_adverse_settlement
from api.infrastructure.payluk_order_bindings import historical_expected
from api.modules.commerce.orchestration_models import FinanceCase, FinanceCaseEvent
from api.modules.commerce.payment_models import PaymentReceipt
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API as CaptureAPI, step

pytestmark = pytest.mark.integration


class API(CaptureAPI):
    async def read(self, phase, data):
        from api.infrastructure.payluk_api import CanonicalRecord
        from api.infrastructure.payluk_execution_models import PaylukAPIBudget
        self.calls.append(phase)
        with self.case[0][0]() as db:
            assert db.get(Poll, self.case[1]).state == 'reading'
            assert db.get(PaylukAPIBudget, self.case[3].PAYLUK_MERCHANT_ID).lease_id
        return CanonicalRecord(data)


@pytest.fixture
def polling(capture):
    cfg, now = verified(capture)
    cfg = cfg.model_copy(update={'PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED': True})
    try:
        yield capture, cfg, now + timedelta(seconds=cfg.PAYLUK_API_MIN_INTERVAL_SECONDS)
    finally:
        factory = capture[0][0]
        with factory.begin() as db:
            ids = list(db.scalars(select(OutboxEvent.id).where(OutboxEvent.event_type == EVENT,
                OutboxEvent.refs['attempt_id'].astext == str(capture[1]))))
            db.execute(delete(Poll).where(Poll.attempt_id == capture[1]))
            db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(ids)))
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))


def run(polling, api=None, now=None):
    capture, cfg, at = polling
    at = now or at
    factory = capture[0][0]
    with factory.begin() as db:
        sweep(db, cfg, now=at)
        event = db.get(Poll, capture[1]).event_id
    jobs.consume(factory, event, {EVENT: accept_event}, now=at)
    return asyncio.run(process_event(factory, event, config=cfg, adapter=api or API(capture), now=at))


def test_healthy_repeated_poll_uses_durable_schedule(polling):
    capture, cfg, now = polling
    assert run(polling) == 'ready'
    with capture[0][0]() as db:
        row = db.get(Poll, capture[1])
        event, due = row.event_id, row.next_at
        assert row.encrypted_record and row.record_digest
        assert (due-now).total_seconds() == cfg.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS
    assert asyncio.run(process_event(capture[0][0], event, config=cfg, adapter=API(capture), now=now)) == 'deferred'
    assert run(polling, now=due) == 'ready'
    with capture[0][0]() as db:
        assert db.get(Poll, capture[1]).event_id != event


@pytest.mark.parametrize('status,state', [('REFUNDED','CLOSED'), ('SPLIT','CLOSED'), ('DISPUTED','OPENED'), ('CLAIMED','CLOSED')])
def test_changed_escrow_creates_review_and_blocks_capture(polling, status, state):
    capture, cfg, now = polling
    api = API(capture)
    api.escrow_data.update(status=status, state=state)
    assert run(polling, api) == 'review'
    with capture[0][0]() as db:
        row = db.get(Poll, capture[1])
        assert row.encrypted_record and row.reason == 'provider_settlement_review'
        case = db.scalar(select(FinanceCase).where(FinanceCase.target_kind == 'settlement', FinanceCase.target_id == capture[1]))
        assert case.financial_hold
        assert db.scalar(select(FinanceCaseEvent.evidence_kind).where(FinanceCaseEvent.case_id == case.id)) == 'payluk_poll'
        expected = historical_expected(db, capture[0][2], capture[1], config=cfg)
        with pytest.raises(CaptureNeedsReview): ensure_no_adverse_settlement(db, expected, config=cfg)
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0


def test_timeout_retains_retry_and_shared_cooldown(polling):
    capture, cfg, now = polling
    class Failed(API):
        async def escrow(self, *args, **kwargs): raise TimeoutError()
    assert run(polling, Failed(capture)) == 'ready'
    with capture[0][0]() as db:
        row = db.get(Poll, capture[1])
        assert row.attempts == 1 and row.next_at >= now + timedelta(seconds=60)
        assert row.reason == 'provider_unavailable'


def test_polling_is_explicitly_opt_in(polling):
    capture, cfg, now = polling
    with capture[0][0].begin() as db:
        assert sweep(db, capture[3], now=now) == 0
        assert db.get(Poll, capture[1]) is None


def test_lost_worker_delivery_is_recovered_after_lease(polling):
    capture, cfg, now = polling
    factory = capture[0][0]
    with factory.begin() as db:
        sweep(db, cfg, now=now)
        old = db.get(Poll, capture[1]).event_id
    jobs.consume(factory, old, {EVENT: accept_event}, now=now)
    # Crash after durable consume, before provider IO.
    later = now + timedelta(seconds=cfg.PAYLUK_VERIFICATION_LEASE_SECONDS + 1)
    assert run(polling, now=later) == 'ready'
    assert asyncio.run(process_event(factory, old, config=cfg, adapter=API(capture), now=later)) == 'stale'


def test_exhausted_reads_open_review_and_do_not_retry_forever(polling):
    capture, cfg, now = polling
    class Failed(API):
        async def escrow(self, *args, **kwargs): raise TimeoutError()
    for _ in range(cfg.PAYLUK_VERIFICATION_MAX_ATTEMPTS):
        state = run(polling, Failed(capture), now=now)
        with capture[0][0]() as db:
            now = db.get(Poll, capture[1]).next_at + timedelta(seconds=1)
    assert state == 'review'
    with capture[0][0].begin() as db:
        assert sweep(db, cfg, now=now) == 0
        assert db.get(Poll, capture[1]).reason == 'settlement_read_limit'


def test_populated_monitor_history_blocks_schema_downgrade(polling):
    import importlib
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import SQLAlchemyError
    capture, cfg, now = polling
    assert run(polling) == 'ready'
    migration = importlib.import_module('api.v1.database.migrations.versions.c03g20261117g_payluk_settlement_poll')
    with capture[0][0].begin() as db:
        with pytest.raises(SQLAlchemyError, match='Settlement polling evidence must be retained'):
            with db.begin_nested():
                with Operations.context(MigrationContext.configure(db.connection())):
                    migration.downgrade()
        assert db.get(Poll, capture[1]).encrypted_record


def test_shared_budget_defers_without_provider_io(polling):
    from api.infrastructure.payluk_execution_models import PaylukAPIBudget
    capture, cfg, now = polling
    with capture[0][0].begin() as db:
        budget = db.get(PaylukAPIBudget, cfg.PAYLUK_MERCHANT_ID)
        budget.next_at = now + timedelta(seconds=600)
    api = API(capture)
    assert run(polling, api) == 'deferred'
    assert api.calls == []
