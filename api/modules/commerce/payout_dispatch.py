"""Durable post-consumer payout execution with bounded watchdog/lookup recovery."""

import asyncio
from datetime import timedelta
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.telemetry import observe, span
from api.v1.utils.config import settings

from . import payout_adapters, payouts
from .execution_models import PayoutDispatch
from .finance_cases import open_case
from .payout_models import PayoutRequest

EVENTS = {"commerce.payout.execute", "commerce.payout.recover"}
# Accepted adapters must be registered by trusted startup wiring, never browser
# input/environment booleans. Empty means no SDK/network call is possible.
ADAPTERS = {}


def accept_event(db, event):
    ident = UUID(event.refs["payout_id"])
    if not db.get(PayoutRequest, ident):
        return
    db.execute(
        insert(PayoutDispatch)
        .values(payout_id=ident, phase="queued", attempts=0, updated_at=utcnow())
        .on_conflict_do_nothing()
    )


def stop_watchdog(db, row):
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    row.recovery_id = None


def recovery(db, row, due):
    stop_watchdog(db, row)
    deadline = jobs.schedule(
        db, "commerce.payout.recover", {"payout_id": row.payout_id}, due
    )
    row.recovery_id = deadline.id
    db.flush()


async def _process_event(factory, event_id, *, adapters=None, now=None):
    supplied_now = now
    now = now or utcnow()
    registry = ADAPTERS if adapters is None else adapters
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type not in EVENTS:
            return "irrelevant"
        ident = UUID(event.refs["payout_id"])
        row = db.scalar(
            select(PayoutDispatch)
            .where(PayoutDispatch.payout_id == ident)
            .with_for_update()
        )
        payout = db.get(PayoutRequest, ident)
        if not row or not payout:
            return "missing"
        terminal = payout.state in {"succeeded", "reversed"} or (
            payout.state == "failed" and payout.restored_at is not None
        )
        if terminal and not payout.reconciliation_required:
            stop_watchdog(db, row)
            row.phase = "completed"
            row.lease_id = None
            row.lease_until = None
            row.updated_at = now
            return row.phase
        if row.phase in {"completed", "needs_review"}:
            return row.phase
        if row.lease_until and row.lease_until > now:
            return "busy"
        if payout.reconciliation_required:
            stop_watchdog(db, row)
            row.phase = "needs_review"
            row.updated_at = now
            open_case(
                db,
                "payout",
                row.payout_id,
                "payout_reconciliation",
                financial_hold=True,
                now=now,
            )
            return row.phase
        if row.phase == "lookup_required" and row.recovery_id:
            scheduled = db.get(PersistedDeadline, row.recovery_id)
            if scheduled and (scheduled.event_id != event.id or scheduled.due_at > now):
                return "scheduled"
        local_restore = payout.state == "failed" and payout.submitted_at is None
        lookup_only = payout.state == "failed"
        adapter = registry.get(payout.provider)
        if adapter is None and not local_restore:
            stop_watchdog(db, row)
            row.phase = "waiting_provider"
            row.updated_at = now
            return row.phase
        if adapter is not None and (
            getattr(adapter, "provider", None) != payout.provider
            or not callable(getattr(adapter, "submit", None))
            or not callable(getattr(adapter, "lookup", None))
        ):
            stop_watchdog(db, row)
            row.phase = "needs_review"
            row.updated_at = now
            open_case(db, "payout", row.payout_id, "dispatch_review_required", now=now)
            return row.phase
        if row.attempts >= _lookup_limit(db, row.payout_id):
            stop_watchdog(db, row)
            row.phase = "needs_review"
            row.updated_at = now
            open_case(db, "payout", row.payout_id, "dispatch_review_required", now=now)
            return row.phase
        lease = uuid4()
        row.lease_id = lease
        row.lease_until = now + timedelta(
            seconds=settings.PAYOUT_EXECUTION_LEASE_SECONDS
        )
        row.phase = "running"
        row.attempts += 1
        row.updated_at = now
        recovery(db, row, row.lease_until)
    # Watchdog is committed before any external call. Payout's separate financial
    # claim is the ultimate no-resend fence even if a worker outlives its lease.
    if local_restore:
        with factory.begin() as db:
            payouts.reconcile_failed(db, ident)
    else:
        try:
            await asyncio.wait_for(
                payout_adapters.execute(
                    factory, ident, adapter, lookup_only=lookup_only
                ),
                timeout=max(settings.PAYOUT_IO_TIMEOUT_SECONDS, 30),
            )
        except TimeoutError:
            with factory.begin() as db:
                payouts.mark_unknown(db, ident)
    completed_at = supplied_now or utcnow()
    with factory.begin() as db:
        row = db.scalar(
            select(PayoutDispatch)
            .where(PayoutDispatch.payout_id == ident)
            .with_for_update()
        )
        payout = db.get(PayoutRequest, ident)
        if not row or not payout:
            return "missing"
        if row.lease_id != lease:
            return "superseded"
        row.lease_id = None
        row.lease_until = None
        row.updated_at = completed_at
        stop_watchdog(db, row)
        if payout.reconciliation_required:
            row.phase = "needs_review"
            open_case(
                db,
                "payout",
                row.payout_id,
                "payout_reconciliation",
                financial_hold=True,
                now=completed_at,
            )
        elif payout.state in {"succeeded", "reversed"} or (
            payout.state == "failed" and payout.restored_at
        ):
            row.phase = "completed"
        elif row.attempts >= _lookup_limit(db, row.payout_id):
            row.phase = "needs_review"
            open_case(
                db, "payout", row.payout_id, "lookup_budget_exhausted", now=completed_at
            )
        else:
            row.phase = "lookup_required"
            recovery(
                db,
                row,
                completed_at + timedelta(seconds=settings.PAYOUT_LOOKUP_DELAY_SECONDS),
            )
        return row.phase


def resume_waiting(db, provider, *, limit=100):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a bounded resume batch")
    rows = list(
        db.scalars(
            select(PayoutDispatch)
            .join(PayoutRequest, PayoutRequest.id == PayoutDispatch.payout_id)
            .where(
                PayoutDispatch.phase == "waiting_provider",
                PayoutRequest.provider == provider,
            )
            .order_by(PayoutDispatch.payout_id)
            .limit(limit)
            .with_for_update(of=PayoutDispatch, skip_locked=True)
        )
    )
    for row in rows:
        row.phase = "queued"
        row.updated_at = utcnow()
        jobs.enqueue(db, "commerce.payout.execute", {"payout_id": row.payout_id})
    db.flush()
    return len(rows)


async def process_event(factory, event_id, *, adapters=None, now=None):
    started = perf_counter()
    outcome = "failed"
    try:
        with span("payout.dispatch"):
            result = await _process_event(factory, event_id, adapters=adapters, now=now)
        outcome = "completed"
        return result
    finally:
        observe("payout.dispatch", outcome, perf_counter() - started)


def _lookup_limit(db, payout_id):
    # Each distinct audited operator command allows one additional canonical read.
    # Total attempts remain monotonic; client retries grant no extra budget.
    from api.modules.admin.commands import payout_lookup_limit

    return payout_lookup_limit(db, payout_id, settings.PAYOUT_LOOKUP_MAX_ATTEMPTS)
