"""Guarded booking requires authoritative quantity coverage and trusted custody approval."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Protocol, Annotated, Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, field_validator
from sqlalchemy import select, func, text as sql
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import MAX_MONEY, decimal_quantity, text
from api.modules.catalog.models import CatalogProduct
from . import ledger, shipments, receipts
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipt_models import ReceiptConfirmation, ReceiptItem
from .execution_models import ItemRelease, ItemReleaseReceipt
from .service import reject


@dataclass(frozen=True)
class Coverage:
    item_id: UUID
    store_id: UUID
    version: UUID
    observed_at: datetime
    confirmed_releasable: Decimal
    deadline_releasable: Decimal
    complete: bool


class CoverageSource(Protocol):
    # Must read authoritative receipt/dispute/refund coverage under the same
    # order lock. Version must change on every eligibility-affecting event.
    def read(self, db, item, *, now) -> Coverage | None: ...


class TrustedRelease(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    event_id: str = Field(min_length=1, max_length=200)
    operation_id: str = Field(min_length=1, max_length=200)
    item_id: UUID
    coverage_version: UUID
    cumulative_quantity: str
    amount_minor: Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]
    currency: Literal["NGN"] = "NGN"
    observed_at: AwareDatetime

    @field_validator("cumulative_quantity")
    @classmethod
    def quantity(cls, value):
        quantity = decimal_quantity(value)
        if quantity <= 0:
            raise ValueError("Use a positive cumulative release quantity")
        return text(quantity)


def latest(db, item_id):
    return db.scalar(
        select(ItemRelease)
        .where(ItemRelease.item_id == item_id)
        .order_by(ItemRelease.cumulative_quantity.desc())
        .limit(1)
    )


def cumulative_money(item, quantity):
    amount = (
        Fraction(item.seller_net_minor) * Fraction(quantity) / Fraction(item.quantity)
    )
    return (2 * amount.numerator + amount.denominator) // (2 * amount.denominator)


def eligible_money(db, item, quantity):
    from . import cancellations, disputes
    from .dispute_models import DisputeItem
    from .allocation import cumulative_eligible_proceeds

    cancelled = cancellations.held_quantity(db, item.id)
    disputed = disputes.held_quantity(db, item.id)
    held = db.scalar(
        select(func.coalesce(func.sum(DisputeItem.required_hold_minor), 0)).where(
            DisputeItem.item_id == item.id
        )
    )
    blocked_minor = min(item.seller_net_minor, held + cumulative_money(item, cancelled))
    return cumulative_eligible_proceeds(
        seller_net_minor=item.seller_net_minor,
        purchased_quantity=str(item.quantity),
        blocked_quantity=str(cancelled + disputed),
        blocked_minor=int(blocked_minor),
        released_quantity=str(quantity),
    )


@observed("release.assess")
def assess(db, order, item, source: CoverageSource | None = None, *, now=None):
    now = now or utcnow()
    tracking = shipments.view(db, order, now=now)
    proof = receipts.handover(db, order.id)
    blockers = []
    from .payouts import unresolved_store

    if unresolved_store(db, order.store_id):
        blockers.append("financial_reconciliation_required")
    if not tracking or not proof or str(item.id) not in proof.data.get("item_ids", []):
        blockers.append("handover_unverified")
    if not tracking or tracking["payment_blocked"]:
        blockers.append("payment_recovery_required")
    if tracking and tracking["cancellation_requested"]:
        blockers.append("cancellation_pending")
    from .cancellations import held_quantity

    cancelled = held_quantity(db, item.id)
    if cancelled >= item.quantity:
        blockers.append("item_cancellation_pending")
    from .retention_models import RetentionAcceptance

    if db.scalar(
        select(RetentionAcceptance.id)
        .where(RetentionAcceptance.terms["item_ids"].contains([str(item.id)]))
        .limit(1)
    ):
        blockers.append("revised_price_settlement_pending")
    coverage = source.read(db, item, now=now) if source is not None else None
    if coverage is None or coverage.complete is not True:
        blockers.append("dispute_workflow_unavailable")
    cap = Decimal(0)
    version = None
    valid = False
    if coverage is not None and coverage.complete is True:
        confirmed = receipts.confirmed(db, item.id)
        try:
            conf = decimal_quantity(coverage.confirmed_releasable)
            due = decimal_quantity(coverage.deadline_releasable)
            version = UUID(str(coverage.version))
            valid = (
                coverage.item_id == item.id
                and coverage.store_id == order.store_id
                and coverage.observed_at.tzinfo is not None
                and coverage.observed_at <= now
                and Decimal(0) <= conf <= confirmed
                and max(Decimal(0), confirmed + due - item.quantity)
                <= conf
                <= due
                <= item.quantity
            )
        except (ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            blockers.append("invalid_dispute_coverage")
        elif proof and now >= proof.occurred_at:
            cap = due if now >= proof.occurred_at + timedelta(days=3) else conf
    old = latest(db, item.id)
    from .disputes import held_quantity as disputed_quantity

    disputed = disputed_quantity(db, item.id)
    if disputed:
        cap = min(cap, max(Decimal(0), item.quantity - disputed - cancelled))
        if disputed >= item.quantity:
            blockers.append("item_dispute_pending")
    cap = min(cap, max(Decimal(0), item.quantity - cancelled))
    oldqty = old.cumulative_quantity if old else Decimal(0)
    if eligible_money(db, item, cap) < (old.cumulative_minor if old else 0):
        blockers.append("existing_release_amount_requires_resolution")
    if cap < oldqty:
        blockers.append("existing_release_requires_resolution")
    if cap <= oldqty:
        blockers.append("no_additional_release_quantity")
    return {
        "blockers": blockers,
        "coverage_version": str(version) if version else None,
        "coverage_observed_at": coverage.observed_at if valid else None,
        "confirmed_releasable_quantity": text(conf if valid else Decimal(0)),
        "cumulative_quantity": text(cap),
        "cumulative_minor": eligible_money(db, item, cap),
        "released_quantity": text(oldqty),
        "released_minor": old.cumulative_minor if old else 0,
    }


@observed("release.book")
def apply(db, fact: TrustedRelease, source: CoverageSource | None = None, *, now=None):
    now = now or utcnow()
    stub = db.get(LedgerItem, fact.item_id)
    if not stub:
        reject("Financial item unavailable", 404)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == stub.order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    item = db.scalar(
        select(LedgerItem).where(LedgerItem.id == stub.id).with_for_update()
    )
    for domain, key in [("event", fact.event_id), ("operation", fact.operation_id)]:
        db.execute(
            sql("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {"scope": "item-release-" + domain + ":" + fact.provider + ":" + key},
        )
    payload = fact.model_dump(mode="json")
    fingerprint = ledger.digest(payload)
    seen = db.scalar(
        select(ItemReleaseReceipt).where(
            ItemReleaseReceipt.provider == fact.provider,
            ItemReleaseReceipt.event_id == fact.event_id,
        )
    )
    if seen:
        if seen.fingerprint != fingerprint:
            reject("Conflicting release event")
        return db.get(ItemRelease, seen.release_id)
    economic = dict(payload)
    economic.pop("event_id")
    economic_fingerprint = ledger.digest(economic)
    old_operation = db.scalar(
        select(ItemRelease).where(
            ItemRelease.provider == fact.provider,
            ItemRelease.operation_id == fact.operation_id,
        )
    )
    if old_operation:
        if old_operation.fingerprint != economic_fingerprint:
            reject("Conflicting release operation")
        db.add(
            ItemReleaseReceipt(
                release_id=old_operation.id,
                provider=fact.provider,
                event_id=fact.event_id,
                fingerprint=fingerprint,
            )
        )
        db.flush()
        return old_operation
    scope = shipments.paid_scope(db, order)
    proof = receipts.handover(db, order.id)
    if (
        not scope
        or scope[0].provider != fact.provider
        or not proof
        or str(item.id) not in proof.data.get("item_ids", [])
        or not proof.occurred_at <= fact.observed_at <= now
    ):
        reject("Current paid scope, provider and verified handover are required")
    plan = assess(db, order, item, source, now=now)
    if plan["blockers"] or plan["coverage_version"] != str(fact.coverage_version):
        reject("Current authoritative dispute coverage is required")
    if fact.observed_at < plan["coverage_observed_at"]:
        reject("Provider approval precedes its coverage snapshot")
    if fact.observed_at < proof.occurred_at + timedelta(days=3):
        confirmed_at = db.scalar(
            select(func.max(ReceiptConfirmation.confirmed_at))
            .join(ReceiptItem, ReceiptItem.receipt_id == ReceiptConfirmation.id)
            .where(ReceiptItem.item_id == item.id)
        )
        if not confirmed_at or fact.observed_at < confirmed_at:
            reject("Provider approval precedes receipt confirmation")
    qty = decimal_quantity(fact.cumulative_quantity)
    product = db.get(CatalogProduct, UUID(item.terms["selection"]["product_id"]))
    if product and product.quantity_kind == "count":
        if (
            Fraction(qty)
            * Fraction(item.terms["selection"]["base_quantity"])
            / Fraction(item.quantity)
        ).denominator != 1:
            reject("Release a whole number of physical items")
    elif not product and qty != item.quantity:
        reject("Partial release requires known product measurement terms")
    previous = latest(db, item.id)
    oldqty = previous.cumulative_quantity if previous else Decimal(0)
    oldmoney = previous.cumulative_minor if previous else 0
    if not oldqty < qty <= decimal_quantity(plan["cumulative_quantity"]):
        reject("Release quantity exceeds current eligibility")
    # An automatic approval cannot precede the actual three-day window.
    if qty > decimal_quantity(
        plan["confirmed_releasable_quantity"]
    ) and fact.observed_at < proof.occurred_at + timedelta(days=3):
        reject("Automatic release window has not elapsed")
    total = eligible_money(db, item, qty)
    delta = total - oldmoney
    if fact.amount_minor != delta or (
        previous and fact.observed_at < previous.observed_at
    ):
        reject("Release amount or chronology does not match cumulative quantity")
    row = ItemRelease(
        id=uuid4(),
        order_id=order.id,
        item_id=item.id,
        provider=fact.provider,
        event_id=fact.event_id,
        operation_id=fact.operation_id,
        fingerprint=economic_fingerprint,
        coverage_version=fact.coverage_version,
        cumulative_quantity=qty,
        cumulative_minor=total,
        amount_minor=delta,
        observed_at=fact.observed_at,
        recorded_at=now,
    )
    db.add(row)
    db.flush()
    if delta:
        ledger.transfer(
            db,
            order.store_id,
            item.id,
            ledger.ProceedsTransfer(
                operation_id=row.id,
                authority_id=str(row.id),
                authority_kind="receipt_confirmed"
                if fact.observed_at < proof.occurred_at + timedelta(days=3)
                else "release_deadline",
                source="seller_held",
                target="seller_available",
                amount_minor=delta,
            ),
            now=now,
        )
    db.add(
        ItemReleaseReceipt(
            release_id=row.id,
            provider=fact.provider,
            event_id=fact.event_id,
            fingerprint=fingerprint,
        )
    )
    db.flush()
    return row
