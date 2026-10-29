"""Durable releases with local quantity coverage and separately gated custody adapters."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy import text as sql

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.telemetry import observed_async
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import decimal_quantity, text
from api.v1.utils.config import settings

from . import item_release, ledger, shipments
from .finance_cases import open_case
from .ledger_models import LedgerItem
from .orchestration_models import ReleaseIntent, ReleaseResponse
from .order_models import CheckoutOrder
from .service import reject

EVENTS = {"commerce.release.execute", "commerce.release.recover"}
ADAPTERS = {}
from .coverage import LocalCoverage

COVERAGE_SOURCE = LocalCoverage() if settings.DISPUTE_COVERAGE_ENABLED else None
ACTIVE = {
    "prepared",
    "submitting",
    "unknown",
    "pending",
    "waiting_provider",
    "needs_review",
}
TERMINAL = {"approved", "failed", "cancelled", "needs_review"}


@dataclass(frozen=True)
class Submission:
    provider: str
    reference: str
    item_id: UUID
    coverage_version: UUID
    cumulative_quantity: str
    amount_minor: int
    currency: str = "NGN"


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    reference: str = Field(min_length=1, max_length=80)
    event_id: str = Field(min_length=1, max_length=200)
    outcome: Literal["pending", "approved", "failed"]
    observed_at: AwareDatetime
    approval: item_release.TrustedRelease | None = None

    @model_validator(mode="after")
    def approval_binding(self):
        if self.outcome == "approved":
            if (
                not self.approval
                or self.approval.provider != self.provider
                or self.approval.event_id != self.event_id
                or self.approval.observed_at != self.observed_at
            ):
                raise ValueError("Approval must match its verified result")
        elif self.approval is not None:
            raise ValueError("Only an approved result carries release authority")
        return self


class Adapter(Protocol):
    provider: str

    async def submit(self, request: Submission) -> Result: ...
    async def lookup(self, reference: str) -> Result | None: ...


def locked(db, ident):
    stub = db.get(ReleaseIntent, ident)
    if not stub:
        reject("Release work unavailable", 404)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    item = db.scalar(
        select(LedgerItem).where(LedgerItem.id == stub.item_id).with_for_update()
    )
    row = db.scalar(
        select(ReleaseIntent)
        .where(ReleaseIntent.id == ident)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return order, item, row


@observed("release.prepare")
def prepare(db, item_id, source=None, *, now=None):
    now = now or utcnow()
    source = source if source is not None else COVERAGE_SOURCE
    stub = db.get(LedgerItem, item_id)
    if not stub:
        return None
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    item = db.scalar(
        select(LedgerItem).where(LedgerItem.id == item_id).with_for_update()
    )
    if not order or not item:
        return None
    active = db.scalar(
        select(ReleaseIntent).where(
            ReleaseIntent.item_id == item.id, ReleaseIntent.state.in_(ACTIVE)
        )
    )
    if active:
        return active
    plan = item_release.assess(db, order, item, source, now=now)
    if plan["blockers"]:
        return None
    version = UUID(plan["coverage_version"])
    qty = decimal_quantity(plan["cumulative_quantity"])
    old = db.scalar(
        select(ReleaseIntent).where(
            ReleaseIntent.item_id == item.id,
            ReleaseIntent.coverage_version == version,
            ReleaseIntent.cumulative_quantity == qty,
        )
    )
    if old:
        return old
    scope = shipments.paid_scope(db, order)
    if not scope:
        return None
    ident = uuid4()
    payload = {
        "item_id": str(item.id),
        "provider": scope[0].provider,
        "coverage_version": str(version),
        "cumulative_quantity": text(qty),
        "amount_minor": plan["cumulative_minor"] - plan["released_minor"],
    }
    row = ReleaseIntent(
        id=ident,
        order_id=order.id,
        item_id=item.id,
        provider=scope[0].provider,
        reference="mri-" + ident.hex,
        coverage_version=version,
        cumulative_quantity=qty,
        amount_minor=payload["amount_minor"],
        fingerprint=ledger.digest(payload),
        state="prepared",
        created_at=now,
        attempts=0,
    )
    db.add(row)
    db.flush()
    jobs.enqueue(db, "commerce.release.execute", {"intent_id": row.id}, now=now)
    db.flush()
    return row


def prepare_order(db, order, *, now=None):
    if COVERAGE_SOURCE is None:
        return []
    return [
        row
        for ident in db.scalars(
            select(LedgerItem.id)
            .where(LedgerItem.order_id == order.id)
            .order_by(LedgerItem.id)
        )
        if (row := prepare(db, ident, now=now)) is not None
    ]


def accept_event(db, event):
    UUID(
        event.refs["intent_id"]
    )  # Validate reference only; never submit inside consumer.


def stop(db, row):
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    row.recovery_id = None


def schedule(db, row, due):
    stop(db, row)
    deadline = jobs.schedule(db, "commerce.release.recover", {"intent_id": row.id}, due)
    row.recovery_id = deadline.id
    db.flush()


def hold(db, row, reason, now, *, financial=False):
    row.state = "needs_review"
    row.reason = reason
    open_case(db, "release", row.id, reason, financial_hold=financial, now=now)


@observed("release.observe")
def observe(db, intent_id, result: Result, source=None, *, now=None):
    now = now or utcnow()
    source = source if source is not None else COVERAGE_SOURCE
    order, item, row = locked(db, intent_id)
    # Different order locks do not serialize reuse of one provider event.
    db.execute(
        sql("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "release-response:" + result.provider + ":" + result.event_id},
    )
    payload = result.model_dump(mode="json")
    fingerprint = ledger.digest(payload)
    exact = db.scalar(
        select(ReleaseResponse).where(
            ReleaseResponse.intent_id == row.id,
            ReleaseResponse.provider == result.provider,
            ReleaseResponse.event_id == result.event_id,
            ReleaseResponse.fingerprint == fingerprint,
        )
    )
    if not exact:
        db.add(
            ReleaseResponse(
                intent_id=row.id,
                provider=result.provider,
                event_id=result.event_id,
                fingerprint=fingerprint,
                facts=payload,
                recorded_at=now,
            )
        )
        db.flush()
    previous = db.scalar(
        select(ReleaseResponse.id)
        .where(
            ReleaseResponse.provider == result.provider,
            ReleaseResponse.event_id == result.event_id,
            (
                (ReleaseResponse.fingerprint != fingerprint)
                | (ReleaseResponse.intent_id != row.id)
            ),
        )
        .limit(1)
    )
    if previous:
        hold(db, row, "provider_event_conflict", now, financial=True)
        db.flush()
        return row
    if (
        result.provider != row.provider
        or result.reference != row.reference
        or not row.submitted_at
        or not row.submitted_at <= result.observed_at <= now
    ):
        hold(
            db,
            row,
            "provider_binding_mismatch",
            now,
            financial=result.outcome == "approved",
        )
        db.flush()
        return row
    # Every approval, including aliases of an already-booked operation, must
    # preserve the frozen economic binding before any terminal-state shortcut.
    approval = result.approval
    if approval and (
        approval.item_id != row.item_id
        or approval.coverage_version != row.coverage_version
        or decimal_quantity(approval.cumulative_quantity) != row.cumulative_quantity
        or approval.amount_minor != row.amount_minor
    ):
        hold(db, row, "provider_binding_mismatch", now, financial=True)
        db.flush()
        return row
    if row.state == "needs_review":
        return row
    if row.state == "approved":
        if result.outcome == "failed" or (
            result.approval and result.approval.operation_id != row.operation_id
        ):
            hold(db, row, "provider_event_conflict", now, financial=True)
        db.flush()
        return row
    if row.state in {"failed", "cancelled"}:
        if result.outcome == "approved":
            hold(db, row, "provider_event_conflict", now, financial=True)
        db.flush()
        return row
    if result.outcome == "pending":
        row.state = "pending"
    elif result.outcome == "failed":
        row.state = "failed"
    else:
        try:
            with db.begin_nested():
                item_release.apply(db, approval, source, now=now)
        except Exception:
            # Evidence remains outside the failed booking savepoint.
            hold(db, row, "release_booking_blocked", now, financial=True)
        else:
            row.state = "approved"
            row.operation_id = approval.operation_id
    db.flush()
    return row


@observed_async("release.dispatch")
async def process_event(factory, event_id, *, adapters=None, source=None, now=None):
    supplied_now = now
    now = now or utcnow()
    registry = ADAPTERS if adapters is None else adapters
    source = source if source is not None else COVERAGE_SOURCE
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type not in EVENTS:
            return "irrelevant"
        if event.status != "completed":
            return "not_accepted"
        ident = UUID(event.refs["intent_id"])
        if not db.get(ReleaseIntent, ident):
            return "missing"
        order, item, row = locked(db, ident)
        if row.state in TERMINAL:
            return row.state
        if row.lease_until and row.lease_until > now:
            return "busy"
        if row.recovery_id:
            due = db.get(PersistedDeadline, row.recovery_id)
            if due and (due.event_id != event.id or due.due_at > now):
                return "scheduled"
        adapter = registry.get(row.provider)
        if adapter is None:
            stop(db, row)
            row.state = "waiting_provider"
            db.flush()
            return row.state
        if (
            getattr(adapter, "provider", None) != row.provider
            or not callable(getattr(adapter, "submit", None))
            or not callable(getattr(adapter, "lookup", None))
        ):
            hold(db, row, "invalid_provider_adapter", now)
            db.flush()
            return row.state
        if row.attempts >= settings.PAYOUT_LOOKUP_MAX_ATTEMPTS:
            stop(db, row)
            hold(db, row, "lookup_budget_exhausted", now)
            db.flush()
            return row.state
        submit = row.submitted_at is None
        if submit:
            plan = item_release.assess(db, order, item, source, now=now)
            if (
                plan["blockers"]
                or plan["coverage_version"] != str(row.coverage_version)
                or decimal_quantity(plan["cumulative_quantity"])
                != row.cumulative_quantity
                or plan["cumulative_minor"] - plan["released_minor"] != row.amount_minor
            ):
                row.state = "cancelled"
                row.reason = "coverage_changed"
                stop(db, row)
                db.flush()
                if isinstance(source, LocalCoverage) and not plan["blockers"]:
                    prepare(db, item.id, source, now=now)
                return row.state
            row.submitted_at = now
            row.state = "submitting"
        lease = uuid4()
        row.lease_id = lease
        row.lease_until = now + timedelta(
            seconds=settings.PAYOUT_EXECUTION_LEASE_SECONDS
        )
        row.attempts += 1
        schedule(db, row, row.lease_until)
        request = Submission(
            row.provider,
            row.reference,
            row.item_id,
            row.coverage_version,
            text(row.cumulative_quantity),
            row.amount_minor,
        )
    try:
        result = await asyncio.wait_for(
            adapter.submit(request) if submit else adapter.lookup(request.reference),
            timeout=settings.PAYOUT_IO_TIMEOUT_SECONDS,
        )
        if result is not None:
            result = Result.model_validate(result)
    except Exception:
        result = None
    completed = supplied_now or utcnow()
    with factory.begin() as db:
        order, item, row = locked(db, ident)
        if result is not None:
            row = observe(db, ident, result, source, now=completed)
        elif row.state not in TERMINAL:
            row.state = "unknown"
        if row.lease_id != lease:
            return row.state
        row.lease_id = None
        row.lease_until = None
        stop(db, row)
        if row.state not in TERMINAL:
            if row.attempts >= settings.PAYOUT_LOOKUP_MAX_ATTEMPTS:
                hold(db, row, "lookup_budget_exhausted", completed)
            else:
                schedule(
                    db,
                    row,
                    completed + timedelta(seconds=settings.PAYOUT_LOOKUP_DELAY_SECONDS),
                )
        db.flush()
        return row.state


def resume_waiting(db, provider, *, limit=100):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a bounded resume batch")
    rows = list(
        db.scalars(
            select(ReleaseIntent)
            .where(
                ReleaseIntent.provider == provider,
                ReleaseIntent.state == "waiting_provider",
            )
            .order_by(ReleaseIntent.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        row.state = "unknown" if row.submitted_at else "prepared"
        jobs.enqueue(db, "commerce.release.execute", {"intent_id": row.id})
    db.flush()
    return len(rows)
