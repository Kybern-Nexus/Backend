"""Real durable consumer/watchdog recovery; no active provider or second submit."""

# ruff: noqa: F401
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID
from sqlalchemy import select, func
import pytest
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.modules.commerce import payout_dispatch as dispatch
from api.modules.commerce.execution_models import PayoutDispatch
from api.modules.commerce.payout_models import PayoutRequest
from verification.test_payout_execution import FakeAdapter
from verification.test_payouts import (
    eligible_scope as eligible_scope,
    available_scope as available_scope,
    payout_scope as payout_scope,
    reserve,
    observation,
    balances,
)
from verification.test_commerce_ledger import (
    funded as funded,
    scenario as scenario,
    prepared as prepared,
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
)

pytestmark = pytest.mark.integration


def event_for(scope, result):
    with scope.ctx[0]() as db:
        return db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.payout.execute",
                OutboxEvent.refs["payout_id"].astext == result["id"],
            )
        )


def consume(scope, event_id, *, now=None):
    return jobs.consume(
        scope.ctx[0],
        event_id,
        {kind: dispatch.accept_event for kind in dispatch.EVENTS},
        now=now,
    )


def recover(scope, result):
    with scope.ctx[0]() as db:
        row = db.get(PayoutDispatch, UUID(result["id"]))
        deadline = db.get(PersistedDeadline, row.recovery_id)
        due, ident = deadline.due_at, deadline.event_id
    # The real dispatcher repeats bounded batches. Other domain deadlines may
    # precede this test's watchdog; one batch need not contain our event.
    for _ in range(50):
        jobs.promote_deadlines(scope.ctx[0], now=due + timedelta(seconds=1))
        with scope.ctx[0]() as db:
            if db.get(OutboxEvent, ident):
                break
    else:
        pytest.fail("Payout recovery deadline was not promoted within bounded ticks")
    assert consume(scope, ident, now=due + timedelta(seconds=1)) == "completed"
    return ident, due + timedelta(seconds=1)


def test_unconfigured_provider_waits_without_claim_and_can_resume_once(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    assert event and consume(scope, event) == "completed"
    assert (
        asyncio.run(dispatch.process_event(scope.ctx[0], event, adapters={}))
        == "waiting_provider"
    )
    with scope.ctx[0]() as db:
        row = db.get(PayoutDispatch, UUID(result["id"]))
        assert row.attempts == 0 and row.recovery_id is None
        assert db.get(PayoutRequest, UUID(result["id"])).state == "requested"
    with scope.ctx[0].begin() as db:
        assert dispatch.resume_waiting(db, scope.provider) == 1
        assert dispatch.resume_waiting(db, scope.provider) == 0
    adapter = FakeAdapter(scope, result)
    # Replay is harmless; durable queued state and financial claim are authoritative.
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "completed"
    )
    assert adapter.submits == 1 and adapter.lookups == 0


def test_timeout_recovery_uses_durable_lookup_and_never_resends(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    assert consume(scope, event) == "completed"
    adapter = FakeAdapter(scope, result, timeout=True)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "lookup_required"
    )
    recovery, due = recover(scope, result)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], recovery, adapters={scope.provider: adapter}, now=due
            )
        )
        == "completed"
    )
    assert (
        adapter.submits == 1
        and adapter.lookups == 1
        and balances(scope)["seller_processing"] == 0
    )
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], recovery, adapters={scope.provider: adapter}, now=due
            )
        )
        == "completed"
    )
    assert adapter.lookups == 1


def test_worker_loss_after_submission_has_committed_watchdog_and_lookup_only(
    eligible_scope,
):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    consume(scope, event)

    class Crash(FakeAdapter):
        async def submit(self, request):
            self.submits += 1
            with self.scope.ctx[0]() as db:
                row = db.get(PayoutDispatch, UUID(result["id"]))
                assert (
                    row.recovery_id
                    and db.get(PersistedDeadline, row.recovery_id).status == "pending"
                )
            raise asyncio.CancelledError()

    adapter = Crash(scope, result)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
    recovery, due = recover(scope, result)
    safe = FakeAdapter(scope, result)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], recovery, adapters={scope.provider: safe}, now=due
            )
        )
        == "completed"
    )
    assert adapter.submits == 1 and safe.submits == 0 and safe.lookups == 1


def test_dispatch_attempt_budget_escalates_without_freeing_unknown_funds(
    eligible_scope, monkeypatch
):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    consume(scope, event)
    monkeypatch.setattr(
        dispatch,
        "settings",
        SimpleNamespace(
            PAYOUT_LOOKUP_MAX_ATTEMPTS=1,
            PAYOUT_IO_TIMEOUT_SECONDS=30,
            PAYOUT_EXECUTION_LEASE_SECONDS=120,
            PAYOUT_LOOKUP_DELAY_SECONDS=60,
        ),
    )
    adapter = FakeAdapter(scope, result, timeout=True)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "needs_review"
    )
    assert balances(scope)["seller_processing"] == result["amount_minor"]
    with scope.ctx[0]() as db:
        row = db.get(PayoutDispatch, UUID(result["id"]))
        assert row.recovery_id is None and row.lease_id is None
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "needs_review"
    )
    assert adapter.submits == 1


def test_parallel_delivery_respects_execution_lease(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    consume(scope, event)

    async def run():
        entered = asyncio.Event()
        finish = asyncio.Event()

        class Blocking(FakeAdapter):
            async def submit(self, request):
                self.submits += 1
                entered.set()
                await finish.wait()
                return observation(scope, result, observed_at=utcnow())

        adapter = Blocking(scope, result)
        first = asyncio.create_task(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        await entered.wait()
        assert (
            await dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
            == "busy"
        )
        finish.set()
        assert await first == "completed"
        assert adapter.submits == 1

    asyncio.run(run())


def test_duplicate_original_events_do_not_skip_lookup_delay(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    consume(scope, event)
    adapter = FakeAdapter(scope, result, timeout=True)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "lookup_required"
    )
    with scope.ctx[0]() as db:
        row = db.get(PayoutDispatch, UUID(result["id"]))
        recovery_id = row.recovery_id
    for _ in range(3):
        assert (
            asyncio.run(
                dispatch.process_event(
                    scope.ctx[0], event, adapters={scope.provider: adapter}
                )
            )
            == "scheduled"
        )
    with scope.ctx[0]() as db:
        row = db.get(PayoutDispatch, UUID(result["id"]))
        assert row.attempts == 1 and row.recovery_id == recovery_id
    assert adapter.submits == 1 and adapter.lookups == 0


def test_hung_sdk_is_cancelled_and_keeps_financial_submission_unknown(
    eligible_scope, monkeypatch
):
    scope = eligible_scope
    result = reserve(scope)
    event = event_for(scope, result)
    consume(scope, event)
    monkeypatch.setattr(
        dispatch,
        "settings",
        SimpleNamespace(
            PAYOUT_LOOKUP_MAX_ATTEMPTS=12,
            PAYOUT_EXECUTION_LEASE_SECONDS=120,
            PAYOUT_LOOKUP_DELAY_SECONDS=60,
            PAYOUT_IO_TIMEOUT_SECONDS=0.01,
        ),
    )

    class Hung(FakeAdapter):
        cancelled = False

        async def submit(self, request):
            self.submits += 1
            try:
                await asyncio.Event().wait()
            finally:
                self.cancelled = True

    adapter = Hung(scope, result)
    assert (
        asyncio.run(
            dispatch.process_event(
                scope.ctx[0], event, adapters={scope.provider: adapter}
            )
        )
        == "lookup_required"
    )
    assert adapter.cancelled and adapter.submits == 1
    with scope.ctx[0]() as db:
        assert db.get(PayoutRequest, UUID(result["id"])).state == "unknown"
    assert balances(scope)["seller_processing"] == result["amount_minor"]


def test_sdk_timeout_must_be_shorter_than_lease():
    from verification.test_telemetry import config

    assert (
        config(
            PAYOUT_EXECUTION_LEASE_SECONDS=30, PAYOUT_IO_TIMEOUT_SECONDS=0.2
        ).PAYOUT_IO_TIMEOUT_SECONDS
        == 0.2
    )
    with pytest.raises(ValueError, match="shorter"):
        config(PAYOUT_EXECUTION_LEASE_SECONDS=30, PAYOUT_IO_TIMEOUT_SECONDS=30)


def test_timeout_recovery_survives_an_older_deadline_backlog(eligible_scope):
    from sqlalchemy import delete

    scope = eligible_scope
    with scope.ctx[0].begin() as db:
        rows = [
            jobs.schedule(
                db,
                "test.payout.backlog",
                {"user_id": scope.ctx[2]},
                utcnow() - timedelta(minutes=2),
            )
            for _ in range(105)
        ]
        db.flush()
        scheduled = [(row.id, row.event_id) for row in rows]
    try:
        result = reserve(scope)
        event = event_for(scope, result)
        assert consume(scope, event) == "completed"
        adapter = FakeAdapter(scope, result, timeout=True)
        assert (
            asyncio.run(
                dispatch.process_event(
                    scope.ctx[0], event, adapters={scope.provider: adapter}
                )
            )
            == "lookup_required"
        )
        recovery, due = recover(scope, result)
        assert (
            asyncio.run(
                dispatch.process_event(
                    scope.ctx[0], recovery, adapters={scope.provider: adapter}, now=due
                )
            )
            == "completed"
        )
        assert adapter.submits == adapter.lookups == 1
        assert balances(scope)["seller_processing"] == 0
    finally:
        with scope.ctx[0].begin() as db:
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.id.in_([i for i, _ in scheduled])
                )
            )
            db.execute(
                delete(OutboxEvent).where(OutboxEvent.id.in_([i for _, i in scheduled]))
            )
