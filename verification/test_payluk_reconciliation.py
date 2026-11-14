"""Real PostgreSQL outbox, leases, quota and canonical-read recovery."""

import asyncio
from datetime import timedelta
from decimal import Decimal
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, func

from verification.test_payluk_persistence import account, work, payload, receive  # noqa: F401
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_execution_models import PaylukVerification, PaylukAPIBudget
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_reconciliation import accept_event, process_event, sweep

pytestmark = pytest.mark.integration


@pytest.fixture
def execution(account, work):
    factory, actor, config = account
    config = config.model_copy(update={"PAYLUK_STAGING_RECONCILIATION_ENABLED": True})
    scope = factory, actor, config
    try:
        yield scope
    finally:
        with factory.begin() as db:
            ids = list(db.scalars(select(PaylukVerification.id).join(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID)))
            if ids:
                wanted = [str(v) for v in ids]
                work[2].update(db.scalars(select(OutboxEvent.id).where(OutboxEvent.refs["verification_id"].astext.in_(wanted))))
                work[3].update(db.scalars(select(PersistedDeadline.id).where(PersistedDeadline.refs["verification_id"].astext.in_(wanted))))
                db.execute(delete(PaylukVerification).where(PaylukVerification.id.in_(ids)))
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id == config.PAYLUK_MERCHANT_ID))


def create(scope, *, record_id="b" * 24):
    raw = payload(scope[2], event="escrow.ongoing", id=record_id, paymentToken="PY_synthetic", amount="1000.10", status="ONGOING", state="OPENED")
    receive(scope, raw)
    with scope[0]() as db:
        row = db.scalar(select(PaylukVerification).join(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == scope[2].PAYLUK_MERCHANT_ID).order_by(PaylukVerification.created_at.desc()))
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.refs["verification_id"].astext == str(row.id), OutboxEvent.event_type == "payluk.verify"))
        return row.id, event.id


class Adapter:
    def __init__(self, scope, verification_id, *, fail=False, mismatch=False):
        self.scope, self.ident, self.fail, self.mismatch = scope, verification_id, fail, mismatch
        self.calls = 0
        self.callback = None

    async def escrow(self, token):
        self.calls += 1
        with self.scope[0]() as db:
            row = db.get(PaylukVerification, self.ident)
            assert row.state == "running" and row.lease_id
            intake = db.get(PaylukWebhookIntake, row.intake_id)
            from api.infrastructure.payluk_persistence import read_notification
            incoming = json.loads(read_notification(intake, self.scope[2]))["data"]
        if self.callback:
            self.callback()
        if self.fail:
            raise PaylukAPIUnavailable(retry_after=120)
        return CanonicalRecord({"id": "c" * 24 if self.mismatch else incoming["id"],
            "paymentToken": token, "amount": Decimal("1000.10"), "fee": Decimal("15.00"),
            "additionalFee": 0, "status": "COMPLETED", "state": "CLOSED", "private": "canonical-bank-detail"})


def run(scope, event_id, adapter, now):
    return asyncio.run(process_event(scope[0], event_id, config=scope[2], adapter=adapter, now=now))


def test_atomic_outbox_and_canonical_read_after_consumption(execution):
    ident, event_id = create(execution)
    assert jobs.consume(execution[0], event_id, {"payluk.verify": accept_event}) == "completed"
    adapter = Adapter(execution, ident)
    assert run(execution, event_id, adapter, utcnow()) == "verified"
    assert run(execution, event_id, adapter, utcnow()) == "verified"
    assert adapter.calls == 1
    with execution[0]() as db:
        row = db.get(PaylukVerification, ident)
        assert row.attempts == 1 and row.lease_id is None
        assert "canonical-bank-detail" not in row.encrypted_canonical
        aad = f"payluk:canonical:v1:{row.id}:{row.intake_id}:{row.canonical_digest}"
        data = json.loads(open_payload(row.encrypted_canonical, aad, execution[2]))
        # A newer canonical state replaces assumptions from an older event.
        assert data["status"] == "COMPLETED"
        assert db.get(PaylukWebhookIntake, row.intake_id).state == "verified"
        assert db.get(PersistedDeadline, row.recovery_id).status == "cancelled"


def test_transient_error_has_durable_retry_and_no_immediate_repeat(execution):
    ident, event_id = create(execution)
    now = utcnow()
    adapter = Adapter(execution, ident, fail=True)
    assert run(execution, event_id, adapter, now) == "retry"
    with execution[0]() as db:
        row = db.get(PaylukVerification, ident)
        deadline = db.get(PersistedDeadline, row.recovery_id)
        assert deadline.due_at >= now + timedelta(seconds=120)
        recovery_event = deadline.event_id
    jobs.promote_deadlines(execution[0], now=now + timedelta(seconds=121))
    adapter.fail = False
    assert run(execution, recovery_event, adapter, now + timedelta(seconds=121)) == "verified"
    assert adapter.calls == 2


def test_budget_defers_other_work_without_spending_a_provider_attempt(execution):
    first, event1 = create(execution)
    second, event2 = create(execution, record_id="c" * 24)
    now = utcnow()
    a, b = Adapter(execution, first), Adapter(execution, second)
    assert run(execution, event1, a, now) == "verified"
    assert run(execution, event2, b, now) == "deferred"
    assert b.calls == 0
    with execution[0]() as db:
        row = db.get(PaylukVerification, second)
        assert row.attempts == 0
        deadline = db.get(PersistedDeadline, row.recovery_id)
        recovery_event = deadline.event_id
    jobs.promote_deadlines(execution[0], now=now + timedelta(seconds=7))
    assert run(execution, recovery_event, b, now + timedelta(seconds=7)) == "verified"


def test_attempt_limit_and_canonical_mismatch_require_review(execution):
    ident, event_id = create(execution)
    adapter = Adapter(execution, ident, mismatch=True)
    assert run(execution, event_id, adapter, utcnow()) == "review"
    assert run(execution, event_id, adapter, utcnow()) == "review"
    assert adapter.calls == 1


def test_unavailable_provider_exhaustion_is_bounded(execution):
    ident, event_id = create(execution)
    limited = execution[:2] + (execution[2].model_copy(update={"PAYLUK_VERIFICATION_MAX_ATTEMPTS": 1}),)
    adapter = Adapter(limited, ident, fail=True)
    assert run(limited, event_id, adapter, utcnow()) == "dead"
    assert run(limited, event_id, adapter, utcnow()) == "dead"
    assert adapter.calls == 1


def test_reclaimed_lease_cannot_be_overwritten_by_an_old_worker(execution):
    ident, event_id = create(execution)
    adapter = Adapter(execution, ident)
    replacement = uuid4()

    def reclaim():
        with execution[0].begin() as db:
            db.get(PaylukVerification, ident).lease_id = replacement
            db.get(PaylukAPIBudget, execution[2].PAYLUK_MERCHANT_ID).lease_id = replacement

    adapter.callback = reclaim
    assert run(execution, event_id, adapter, utcnow()) == "stale"
    with execution[0]() as db:
        assert db.get(PaylukVerification, ident).encrypted_canonical is None
        assert db.get(PaylukAPIBudget, execution[2].PAYLUK_MERCHANT_ID).lease_id == replacement


def test_atomic_inbox_outbox_rolls_back_together(execution, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic enqueue failure")
    monkeypatch.setattr(jobs, "enqueue", fail)
    with pytest.raises(RuntimeError):
        create(execution)
    with execution[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == execution[2].PAYLUK_MERCHANT_ID)) == 0


def test_sweeper_backfills_pending_and_recovers_lost_post_consumer_phase(execution):
    plain = execution[:2] + (execution[2].model_copy(update={"PAYLUK_STAGING_RECONCILIATION_ENABLED": False}),)
    receive(plain, payload(plain[2], event="escrow.ongoing", paymentToken="PY_synthetic"))
    sweep(execution[0], execution[2])
    with execution[0]() as db:
        row = db.scalar(select(PaylukVerification).join(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == execution[2].PAYLUK_MERCHANT_ID))
        assert row and row.recovery_id
        ident, previous_deadline = row.id, row.recovery_id
        deadline = db.get(PersistedDeadline, previous_deadline)
        event_id, due = deadline.event_id, deadline.due_at
    jobs.promote_deadlines(execution[0], now=due + timedelta(seconds=1))
    # Simulate a crash after inbox consumption but before the external phase.
    assert jobs.consume(execution[0], event_id, {"payluk.recover": accept_event}, now=due + timedelta(seconds=1)) == "completed"
    assert sweep(execution[0], execution[2], now=due + timedelta(seconds=2)) == 1
    with execution[0]() as db:
        recovered = db.get(PaylukVerification, ident)
        assert recovered.recovery_id != previous_deadline
        retry = db.get(PersistedDeadline, recovered.recovery_id)
        retry_event = retry.event_id
    jobs.promote_deadlines(execution[0], now=due + timedelta(seconds=3))
    assert run(execution, retry_event, Adapter(execution, ident), due + timedelta(seconds=3)) == "verified"
