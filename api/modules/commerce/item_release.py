"""Guarded booking requires authoritative quantity coverage and trusted custody approval."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy import text as sql

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import MAX_MONEY, decimal_quantity, text

from . import ledger, receipts, shipments
from .execution_models import ItemRelease, ItemReleaseReceipt
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipt_models import ReceiptConfirmation, ReceiptItem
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


def position(db, item_id):
    from .after_sales_models import NetReleaseBasis

    basis = db.scalar(
        select(NetReleaseBasis)
        .where(NetReleaseBasis.item_id == item_id)
        .order_by(NetReleaseBasis.sequence.desc())
        .limit(1)
    )
    if not basis:
        return latest(db, item_id), None
    last = db.scalar(
        select(ItemRelease)
        .where(ItemRelease.item_id == item_id, ItemRelease.epoch_id == basis.id)
        .order_by(ItemRelease.recorded_at.desc(), ItemRelease.id.desc())
        .limit(1)
    )
    return last or basis, basis.id


def eligible_money(db, item, quantity):
    from . import cancellations, disputes
    from .after_sales_models import AfterSaleSettlement
    from .after_sales_settlement import retired, seller_deductions
    from .allocation import cumulative_eligible_proceeds
    from .cancellation_models import CancellationItem
    from .dispute_models import DisputeItem

    cancelled = cancellations.held_quantity(db, item.id)
    disputed = disputes.held_quantity(db, item.id)
    refunded = retired(db, item.id, excluding_cancellations=True)
    total_refunded = retired(db, item.id)
    from .refund_supplements import consumed as supplemental_funding

    effective = max(
        0,
        item.seller_net_minor
        - seller_deductions(db, item.id)
        + supplemental_funding(db, item.id),
    )
    claims = list(db.scalars(select(DisputeItem).where(DisputeItem.item_id == item.id)))
    held = sum(
        c.required_hold_minor
        for c in claims
        if not db.scalar(
            select(AfterSaleSettlement.id).where(
                AfterSaleSettlement.source_kind == "dispute",
                AfterSaleSettlement.source_id == c.case_id,
                AfterSaleSettlement.item_id == item.id,
            )
        )
    )
    pending_cancel = sum(
        (
            c.quantity
            for c in db.scalars(
                select(CancellationItem).where(CancellationItem.item_id == item.id)
            )
            if db.scalar(select(func.commerce_cancellation_active(c.request_id)))
            and not db.scalar(
                select(AfterSaleSettlement.id).where(
                    AfterSaleSettlement.source_kind == "cancellation",
                    AfterSaleSettlement.source_id == c.request_id,
                    AfterSaleSettlement.item_id == item.id,
                )
            )
        ),
        Decimal(0),
    )
    denominator = item.quantity - total_refunded
    cancel_minor = (
        (Fraction(effective) * Fraction(pending_cancel) / Fraction(denominator))
        if denominator > 0
        else Fraction(0)
    )
    blocked_minor = min(
        effective,
        held
        + (2 * cancel_minor.numerator + cancel_minor.denominator)
        // (2 * cancel_minor.denominator),
    )
    return cumulative_eligible_proceeds(
        seller_net_minor=effective,
        purchased_quantity=str(item.quantity),
        blocked_quantity=str(cancelled + disputed + refunded),
        blocked_minor=int(blocked_minor),
        released_quantity=str(quantity),
    )


@observed("release.assess")
def assess(
    db,
    order,
    item,
    source: CoverageSource | None = None,
    *,
    now=None,
    review_case_id=None,
):
    now = now or utcnow()
    tracking = shipments.view(db, order, now=now)
    proof = receipts.receipt_evidence(db, order.id)
    blockers = []
    from .payouts import unresolved_store

    if review_case_id is not None:
        from .orchestration_models import FinanceCase, ReleaseIntent

        review = db.get(FinanceCase, review_case_id)
        intent = (
            db.get(ReleaseIntent, review.target_id)
            if review and review.target_kind == "release"
            else None
        )
        if (
            not review
            or not review.financial_hold
            or review.store_id != order.store_id
            or not intent
            or intent.item_id != item.id
        ):
            reject("A matching active release review is required", 409)

    if unresolved_store(db, order.store_id, excluding_finance_case=review_case_id):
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
        from .after_sales_models import AfterSaleSettlement

        accepted_ids = list(
            db.scalars(
                select(RetentionAcceptance.id).where(
                    RetentionAcceptance.terms["item_ids"].contains([str(item.id)])
                )
            )
        )
        if any(
            not db.scalar(
                select(AfterSaleSettlement.id).where(
                    AfterSaleSettlement.source_kind == "revised_price",
                    AfterSaleSettlement.source_id == ident,
                    AfterSaleSettlement.item_id == item.id,
                )
            )
            for ident in accepted_ids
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
            from .payment_models import PaymentAttempt

            attempt = db.get(PaymentAttempt, item.attempt_id)
            if (proof and proof.kind == "carrier_delivered") or (
                attempt and attempt.provider == "payluk"
            ):
                # Payluk silence release requires a separate seller request and
                # provider notice/claim evidence, never the old local timer.
                cap = conf
            else:
                cap = due if now >= proof.occurred_at + timedelta(days=3) else conf
    old, _epoch = position(db, item.id)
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
    if cap <= oldqty and eligible_money(db, item, cap) <= (
        old.cumulative_minor if old else 0
    ):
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
def apply(
    db,
    fact: TrustedRelease,
    source: CoverageSource | None = None,
    *,
    now=None,
    review_case_id=None,
):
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
    proof = receipts.receipt_evidence(db, order.id)
    if (
        not scope
        or scope[0].provider != fact.provider
        or not proof
        or str(item.id) not in proof.data.get("item_ids", [])
        or not proof.occurred_at <= fact.observed_at <= now
    ):
        reject("Current paid scope, provider and verified handover are required")
    plan = assess(db, order, item, source, now=now, review_case_id=review_case_id)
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
    previous, epoch = position(db, item.id)
    oldqty = previous.cumulative_quantity if previous else Decimal(0)
    oldmoney = previous.cumulative_minor if previous else 0
    if not (
        oldqty <= qty <= decimal_quantity(plan["cumulative_quantity"])
        and (qty > oldqty or eligible_money(db, item, qty) > oldmoney)
    ):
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
        epoch_id=epoch,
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
