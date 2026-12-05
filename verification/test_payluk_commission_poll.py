"""Read-only commission polling against real paid-sale scopes and PostgreSQL jobs."""

# ruff: noqa: F401, F811
import asyncio
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select

from api.infrastructure import payluk_budget as budget
from api.infrastructure import payluk_commission_poll as poll
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.payluk_api import CanonicalRecord, PaylukAPIUnavailable
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionPoll as Poll,
)
from api.modules.commerce import commission_safety, refund_fees
from api.modules.commerce.refund_fee_models import CommissionCollection
from verification.test_payluk_commissions import (
    apply,
    buyer_cart,
    capture,
    case,
    catalog,
    chat,
    commission_mode,
    identity,
    prepared,
    scenario,
    scope,
    seller_order,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def watch(scope, work):
    factory, cfg, ref, item, attempt, now, data = scope
    cfg = cfg.model_copy(
        update={
            "PAYLUK_STAGING_COMMISSION_POLL_ENABLED": True,
            "PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS": 60,
            "PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS": 120,
        }
    )
    apply(scope)
    with factory.begin() as db:
        assert poll.sweep(db, cfg, now=now) == 0
        ident = db.scalar(select(Poll.id).where(Poll.attempt_id == attempt))
    w = SimpleNamespace(
        factory=factory,
        config=cfg,
        item=item,
        attempt=attempt,
        now=now,
        data=data,
        ident=ident,
        scope=scope,
    )
    try:
        yield w
    finally:
        with factory.begin() as db:
            work[2].update(
                db.scalars(
                    select(OutboxEvent.id).where(
                        OutboxEvent.refs["poll_id"].astext == str(ident)
                    )
                )
            )
            db.execute(delete(Poll).where(Poll.id == ident))


def queued(w, *, at=None):
    at = at or w.now + timedelta(seconds=61)
    with w.factory.begin() as db:
        assert poll.sweep(db, w.config, now=at) == 1
        ident = db.get(Poll, w.ident).event_id
    assert (
        jobs.consume(w.factory, ident, {poll.EVENT: poll.accept_event}, now=at)
        == "completed"
    )
    return ident, at


class API:
    def __init__(self, w, *, changes=None, fail=False, callback=None):
        self.data = deepcopy(w.data)
        self.data.update(changes or {})
        self.calls, self.fail, self.callback = 0, fail, callback

    async def transaction(self, reference, *, customer_id=None):
        self.calls += 1
        assert reference == self.data["reference"] and customer_id is None
        if self.callback:
            self.callback()
        if self.fail:
            raise PaylukAPIUnavailable(retry_after=60)
        return CanonicalRecord(self.data)


def run(w, eid, at, api, *, config=None):
    return asyncio.run(
        poll.process_event(
            w.factory, eid, config=config or w.config, adapter=api, now=at
        )
    )


def test_poll_refreshes_same_receipt_without_duplicate_accounting(watch):
    w = watch
    eid, at = queued(w)
    api = API(w)
    assert run(w, eid, at, api) == "ready"
    assert run(w, eid, at, api) == "deferred" and api.calls == 1
    with w.factory() as db:
        row = db.get(Poll, w.ident)
        assert row.checked_at == at and row.fresh_until > at
        assert refund_fees.recorded_total(db, w.item) > 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == w.item)
            )
            == 1
        )


@pytest.mark.parametrize(
    "changes",
    [{"status": "reversed"}, {"amount": "0.01"}, {"id": "e" * 24}, {"currency": "USD"}],
)
def test_adverse_or_mismatched_poll_preserves_review_without_money(watch, changes):
    w = watch
    eid, at = queued(w)
    api = API(w, changes=changes)
    assert run(w, eid, at, api) == "review"
    with w.factory() as db:
        assert db.get(Poll, w.ident).state == "review"
        assert commission_safety.pending(db, attempt_id=w.attempt, now=at)
        assert (
            db.scalar(
                select(func.count())
                .select_from(Observation)
                .where(Observation.attempt_id == w.attempt)
            )
            == 2
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionCollection)
                .where(CommissionCollection.item_id == w.item)
            )
            == 1
        )


def test_stale_poll_fences_even_with_disabled_integration_flags(watch):
    w = watch
    with w.factory() as db:
        deadline = db.get(Poll, w.ident).fresh_until
        assert not commission_safety.pending(db, attempt_id=w.attempt, now=w.now)
        assert commission_safety.pending(
            db, attempt_id=w.attempt, now=deadline + timedelta(seconds=1)
        )
    with w.factory.begin() as db:
        assert (
            poll.sweep(
                db,
                w.config.model_copy(
                    update={"PAYLUK_STAGING_COMMISSION_POLL_ENABLED": False}
                ),
                now=deadline,
            )
            == 0
        )
        assert commission_safety.pending(db, attempt_id=w.attempt, now=deadline)


def test_healthy_read_recovers_overdue_freshness_without_forgiving_review(watch):
    w = watch
    eid, at = queued(w, at=w.now + timedelta(seconds=121))
    with w.factory() as db:
        assert commission_safety.pending(db, attempt_id=w.attempt, now=at)
    assert run(w, eid, at, API(w)) == "ready"
    with w.factory() as db:
        assert not commission_safety.pending(db, attempt_id=w.attempt, now=at)


def test_budget_deferral_makes_no_call_and_does_not_refresh(watch):
    w = watch
    eid, at = queued(w)
    api = API(w)
    with w.factory.begin() as db:
        lease, _ = budget.reserve(db, w.config, now=at)
    assert lease
    try:
        assert run(w, eid, at, api) == "deferred" and api.calls == 0
        with w.factory() as db:
            assert db.get(Poll, w.ident).checked_at is None
    finally:
        budget.release(w.factory, w.config, lease, now=at)


def test_provider_failure_keeps_freshness_and_exhaustion_enters_review(watch):
    w = watch
    w.config = w.config.model_copy(update={"PAYLUK_VERIFICATION_MAX_ATTEMPTS": 2})
    api = API(w, fail=True)
    eid, at = queued(w)
    assert run(w, eid, at, api) == "ready"
    with w.factory() as db:
        row = db.get(Poll, w.ident)
        retry_at, fresh = row.next_at, row.fresh_until
        assert row.checked_at is None
    eid, at = queued(w, at=retry_at + timedelta(seconds=1))
    assert run(w, eid, at, api) == "review" and api.calls == 2
    with w.factory() as db:
        assert db.get(Poll, w.ident).fresh_until == fresh


def test_corrupt_source_never_calls_provider(watch, monkeypatch):
    w = watch
    eid, at = queued(w)
    api = API(w)

    def fail(*args):
        raise ValueError("synthetic unreadable source")

    monkeypatch.setattr(poll, "open_payload", fail)
    assert run(w, eid, at, api) == "review" and api.calls == 0


def test_changed_credentials_hold_original_poll(watch):
    w = watch
    eid, at = queued(w)
    api = API(w)
    cfg = w.config.model_copy(
        update={"PAYLUK_SECRET_KEY": SecretStr("sk_test_different_synthetic")}
    )
    assert run(w, eid, at, api, config=cfg) == "review" and api.calls == 0


def test_late_response_cannot_override_superseding_claim(watch):
    w = watch
    eid, at = queued(w)

    def replace():
        with w.factory.begin() as db:
            db.get(Poll, w.ident).claim_id = uuid4()

    assert run(w, eid, at, API(w, callback=replace)) == "stale"
    with w.factory() as db:
        assert db.get(Poll, w.ident).checked_at is None


def test_disabled_phase_can_resume_its_committed_delivery(watch):
    w = watch
    eid, at = queued(w)
    api = API(w)
    cfg = w.config.model_copy(update={"PAYLUK_STAGING_COMMISSION_POLL_ENABLED": False})
    assert run(w, eid, at, api, config=cfg) == "disabled" and api.calls == 0
    assert run(w, eid, at, api) == "ready"


def test_monitor_window_expiry_does_not_claim_finality(watch):
    w = watch
    with w.factory.begin() as db:
        row = db.get(Poll, w.ident)
        assert (
            poll.sweep(db, w.config, now=row.monitor_until + timedelta(seconds=1)) == 0
        )
        assert row.state == "review"


def test_dead_delivery_enters_review(watch):
    w = watch
    eid, at = queued(w)
    with w.factory.begin() as db:
        db.get(OutboxEvent, eid).status = "dead"
        assert poll.sweep(db, w.config, now=at + timedelta(seconds=61)) == 0
        assert db.get(Poll, w.ident).state == "review"


def test_poll_retains_timestamp_bound_encrypted_snapshot(watch):
    from api.infrastructure.payluk_crypto import open_payload

    w = watch
    eid, at = queued(w)
    assert run(w, eid, at, API(w)) == "ready"
    with w.factory() as db:
        row = db.get(Poll, w.ident)
        assert row.observed_at == at
        assert "synthetic-private-evidence" not in row.encrypted_record
        assert b"synthetic-private-evidence" in open_payload(
            row.encrypted_record, poll.aad(row), w.config
        )


def test_encryption_failure_cannot_refresh_financial_freshness(watch, monkeypatch):
    w = watch
    eid, at = queued(w)
    with w.factory() as db:
        before = db.get(Poll, w.ident).fresh_until

    def fail(*args):
        raise RuntimeError("synthetic archive failure")

    monkeypatch.setattr(poll, "seal", fail)
    with pytest.raises(RuntimeError):
        run(w, eid, at, API(w))
    with w.factory() as db:
        row = db.get(Poll, w.ident)
        assert row.checked_at is None and row.fresh_until == before


def test_poll_registration_and_populated_downgrade_guard(watch, monkeypatch):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    from api.v1.utils.config import settings

    with monkeypatch.context() as patch:
        patch.setattr(settings, "BROKER_URL", SecretStr("amqp://127.0.0.1:1//"))
        from api.infrastructure.worker import handlers
    assert handlers[poll.EVENT] is poll.accept_event
    with pytest.raises(
        DBAPIError, match="Commission monitoring requires explicit archival"
    ):
        # Do not let an unrelated newer migration mask the monitoring guard.
        with watch.factory.begin() as db:
            with Operations.context(MigrationContext.configure(db.connection())):
                import_module(
                    "api.v1.database.migrations.versions.c03q20261118q_commission_poll"
                ).downgrade()


def test_poll_survives_production_session_expiration(watch):
    from sqlalchemy.orm import sessionmaker

    w = watch
    w.factory = sessionmaker(bind=w.factory.kw["bind"], expire_on_commit=True)
    eid, at = queued(w)
    assert run(w, eid, at, API(w)) == "ready"


def test_concurrent_phase_delivery_reads_provider_once(watch):
    w = watch
    eid, at = queued(w)
    api = API(w)

    async def parallel():
        return await asyncio.gather(
            poll.process_event(w.factory, eid, config=w.config, adapter=api, now=at),
            poll.process_event(w.factory, eid, config=w.config, adapter=api, now=at),
        )

    results = asyncio.run(parallel())
    assert "ready" in results and api.calls == 1
