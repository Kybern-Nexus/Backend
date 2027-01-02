"""Receipt facts and durable release reviews, deliberately without bank/escrow effects."""

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import PersistedDeadline, utcnow
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import decimal_quantity, text
from api.v1.utils.config import settings

from . import shipments
from .ledger import digest
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipt_models import ReceiptConfirmation, ReceiptItem, ReleaseReview
from .service import reject
from .shipment_models import LifecycleEvent

BLOCKERS = (
    ["dispute_workflow_unavailable"] if not settings.DISPUTE_COVERAGE_ENABLED else []
) + ["custody_provider_unavailable"]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    quantity: str

    @field_validator("quantity")
    @classmethod
    def valid_quantity(cls, value):
        quantity = decimal_quantity(value)
        if quantity <= 0:
            raise ValueError("Confirm a positive quantity")
        return text(quantity)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    items: list[Selection] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        if len({i.item_id for i in self.items}) != len(self.items):
            raise ValueError("Select each item once")
        return self


def handover(db, order_id):
    return db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order_id,
            LifecycleEvent.kind == "handover_verified",
        )
    )


def ensure_ondo_local_evidence(db, order_id, *, persist: bool = True, now=None):
    """For dispatched Ondo Local Dispatch orders, allow buyer receipt confirmation."""
    from types import SimpleNamespace
    from uuid import uuid5
    from .order_models import CheckoutOrder
    from .shipment_models import FulfilmentControl, OrderFulfilment
    from . import fulfilment_scope
    from api.modules.shipping.models import ShippingBooking

    existing = db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order_id,
            LifecycleEvent.kind == "carrier_delivered",
        )
    )
    if existing is not None:
        return existing
    physical = db.get(OrderFulfilment, order_id)
    if not physical:
        return None
    local_booking = db.scalar(
        select(ShippingBooking).where(
            ShippingBooking.order_id == order_id,
            ShippingBooking.state == "verified",
            ShippingBooking.provider_id.like("ONDO-%"),
        )
    )
    if local_booking is None:
        return None
    if physical.state != "dispatched":
        from api.modules.shipping.local_dispatch_models import ShippingRiderLink

        rider_done = db.scalar(
            select(ShippingRiderLink.id).where(
                ShippingRiderLink.booking_id == local_booking.id,
                ShippingRiderLink.revoked_at.is_(None),
                ShippingRiderLink.rider_status == "delivered",
            )
        )
        if rider_done is None:
            return None
    order = db.get(CheckoutOrder, order_id)
    if not order or order.status != "paid":
        return None
    packed = fulfilment_scope.latest(db, order.id)
    if packed and packed.quantities:
        item_quantities = dict(packed.quantities)
        scope_version = str(packed.scope_version)
    else:
        item_quantities = {
            str(i.id): text(i.quantity)
            for i in db.scalars(
                select(LedgerItem)
                .where(LedgerItem.order_id == order.id)
                .order_by(LedgerItem.id)
            )
            if i.quantity > 0
        }
        scope_version = str(
            uuid5(fulfilment_scope.NAMESPACE, digest([str(order.id), item_quantities]))
        )
    facts = {
        "item_ids": list(item_quantities),
        "item_quantities": item_quantities,
        "scope_version": scope_version,
        "receipt_confirmed": False,
        "funds_released": False,
        "source": "ondo_local_dispatch",
        "booking_id": str(local_booking.id),
        "carrier": "Ondo Local Dispatch",
        "tracking_reference": local_booking.provider_id or "",
    }
    event_time = local_booking.checked_at or now or utcnow()
    if now is not None and event_time > now:
        event_time = now
    if not persist:
        return SimpleNamespace(
            id=None,
            order_id=order.id,
            kind="carrier_delivered",
            data=facts,
            occurred_at=event_time,
        )
    control = db.get(FulfilmentControl, order.id)
    if control is None:
        control = FulfilmentControl(order_id=order.id, revision=0, failed_attempts=0)
        db.add(control)
    control.revision += 1
    event = LifecycleEvent(
        order_id=order.id,
        client_id=uuid5(order.id, "ondo-local-delivery-ready"),
        sequence=control.revision,
        kind="carrier_delivered",
        fingerprint=digest(facts),
        data=facts,
        occurred_at=event_time,
    )
    db.add(event)
    db.flush()
    return event


def receipt_evidence(db, order_id):
    """Code-verified handover or canonical courier delivery permits buyer review.

    Carrier evidence is not buyer receipt, code verification or release authority.
    The existing receipt foreign key references this immutable lifecycle evidence.
    """
    proof = handover(db, order_id)
    if proof is not None:
        return proof
    delivered = db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order_id,
            LifecycleEvent.kind == "carrier_delivered",
        )
    )
    if delivered is not None:
        return delivered
    return ensure_ondo_local_evidence(db, order_id, persist=False)


def uses_provider_release_request(db, order_id):
    """Paid Payluk orders use provider notice/claim, not a local silence clock."""
    from .payment_models import PaymentAttempt

    return (
        db.scalar(
            select(PaymentAttempt.id)
            .join(LedgerItem, LedgerItem.attempt_id == PaymentAttempt.id)
            .where(LedgerItem.order_id == order_id, PaymentAttempt.provider == "payluk")
            .limit(1)
        )
        is not None
    )


def confirmed(db, item_id):
    return db.scalar(
        select(func.coalesce(func.sum(ReceiptItem.quantity), 0)).where(
            ReceiptItem.item_id == item_id
        )
    ) or Decimal(0)


def remaining(db, item):
    from . import cancellations, disputes
    from .after_sales_settlement import retired

    proof = receipt_evidence(db, item.order_id)
    handed = (
        Decimal(
            proof.data.get("item_quantities", {}).get(str(item.id), str(item.quantity))
        )
        if proof and str(item.id) in proof.data.get("item_ids", [])
        else Decimal(0)
    )
    return max(
        Decimal(0),
        min(
            handed,
            item.quantity
            - disputes.held_quantity(db, item.id)
            - cancellations.held_quantity(db, item.id)
            - retired(db, item.id, excluding_cancellations=True),
        )
        - confirmed(db, item.id),
    )


def summary(db, order, *, tracking=None):
    proof = receipt_evidence(db, order.id)
    tracking = tracking or shipments.view(db, order)
    available = bool(
        proof
        and tracking
        and not tracking["payment_blocked"]
        and not tracking["cancellation_requested"]
    )
    items = list(
        db.scalars(
            select(LedgerItem)
            .where(LedgerItem.order_id == order.id)
            .order_by(LedgerItem.line_key)
        )
    )
    if not items:
        return None
    totals = dict(
        db.execute(
            select(ReceiptItem.item_id, func.sum(ReceiptItem.quantity))
            .where(ReceiptItem.item_id.in_([i.id for i in items]))
            .group_by(ReceiptItem.item_id)
        ).all()
    )
    from .execution_models import ItemRelease
    from .payment_models import PaymentAttempt
    from .payouts import unresolved_store
    from .release_orchestration import ADAPTERS, COVERAGE_SOURCE

    released = dict(
        db.execute(
            select(ItemRelease.item_id, func.max(ItemRelease.cumulative_quantity))
            .where(ItemRelease.item_id.in_([i.id for i in items]))
            .group_by(ItemRelease.item_id)
        ).all()
    )
    attempt = db.get(PaymentAttempt, items[0].attempt_id)
    blockers = []
    if COVERAGE_SOURCE is None:
        blockers.append("dispute_workflow_unavailable")
    if not attempt or attempt.provider not in ADAPTERS:
        blockers.append("custody_provider_unavailable")
    if unresolved_store(db, order.store_id):
        blockers.append("financial_reconciliation_required")
    return {
        "handover_verified": bool(proof and proof.kind == "handover_verified"),
        "carrier_delivery_reported": bool(proof and proof.kind == "carrier_delivered"),
        "confirmation_due_at": (
            proof.occurred_at + timedelta(days=3)
            if proof
            and proof.kind == "handover_verified"
            and attempt
            and attempt.provider != "payluk"
            else None
        ),
        "release_enabled": COVERAGE_SOURCE is not None
        and attempt is not None
        and attempt.provider in ADAPTERS,
        "release_blockers": blockers,
        "confirmation_available": available
        and any(remaining(db, i) > 0 for i in items),
        "items": [
            {
                "id": str(i.id),
                "product_name": i.terms["selection"]["product_name"],
                "variant_name": i.terms["selection"]["variant_name"],
                "unit_name": i.terms["selection"]["unit_name"],
                "quantity": text(i.quantity),
                "confirmed_quantity": text(totals.get(i.id, Decimal(0))),
                "remaining_quantity": text(remaining(db, i)),
                "released_quantity": text(released.get(i.id, Decimal(0))),
            }
            for i in items
        ],
    }


def schedule_handover(db, proof):
    from .receipt_reminders import schedule

    schedule(db, proof)
    if uses_provider_release_request(db, proof.order_id):
        return None
    old = db.scalar(
        select(PersistedDeadline).where(
            PersistedDeadline.event_type == "commerce.release.review",
            PersistedDeadline.refs["handover_id"].astext == str(proof.id),
        )
    )
    if old:
        return old
    return jobs.schedule(
        db,
        "commerce.release.review",
        {"order_id": proof.order_id, "handover_id": proof.id},
        proof.occurred_at + timedelta(days=3),
    )


@observed("receipt.review")
def review(db, order, source_id, cause, *, now=None):
    now = now or utcnow()
    old = db.scalar(
        select(ReleaseReview).where(
            ReleaseReview.order_id == order.id,
            ReleaseReview.source_id == source_id,
            ReleaseReview.cause == cause,
        )
    )
    if old:
        return old
    tracked = shipments.view(db, order, now=now)
    blockers = list(
        (summary(db, order, tracking=tracked) or {}).get("release_blockers", BLOCKERS)
    )
    if not tracked or not receipt_evidence(db, order.id):
        blockers.append("handover_unverified")
    if not tracked or tracked["payment_blocked"]:
        blockers.append("payment_recovery_required")
    if tracked and tracked["cancellation_requested"]:
        blockers.append("cancellation_pending")
    row = ReleaseReview(
        order_id=order.id,
        source_id=source_id,
        cause=cause,
        blockers=blockers,
        reviewed_at=now,
    )
    db.add(row)
    db.flush()
    from .release_orchestration import prepare_order

    prepare_order(db, order, now=now)
    return row


@observed("receipt.confirm")
def confirm(db, buyer_id, order_id, command, *, now=None):
    now = now or utcnow()
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == buyer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        reject("Order unavailable", 404)
    ensure_ondo_local_evidence(db, order.id, persist=True, now=now)
    payload = command.model_dump(mode="json")
    payload["items"].sort(key=lambda i: i["item_id"])
    fingerprint = digest(payload)
    old = db.scalar(
        select(ReceiptConfirmation).where(
            ReceiptConfirmation.order_id == order.id,
            ReceiptConfirmation.client_id == command.client_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This receipt confirmation changed")
        return old
    tracked = shipments.view(db, order, now=now)
    proof = receipt_evidence(db, order.id)
    if (
        not proof
        or not tracked
        or tracked["payment_blocked"]
        or tracked["cancellation_requested"]
    ):
        reject(
            "Verified handover or courier-reported delivery and a reconciled payment are required"
        )
    latest = db.scalar(
        select(func.max(ReceiptConfirmation.confirmed_at)).where(
            ReceiptConfirmation.order_id == order.id
        )
    )
    if now < proof.occurred_at or (latest and now < latest):
        reject("Receipt confirmation cannot precede its recorded history")
    items = {
        i.id: i
        for i in db.scalars(
            select(LedgerItem)
            .where(LedgerItem.order_id == order.id)
            .order_by(LedgerItem.id)
            .with_for_update()
        )
    }
    for line in command.items:
        item = items.get(line.item_id)
        if not item or str(item.id) not in proof.data.get("item_ids", []):
            reject("Receipt item unavailable", 404)
        selection = item.terms["selection"]
        # Product quantity kind is immutable through catalog APIs. Conversion uses
        # frozen paid base quantity, never a merchant's later unit definition.
        product = db.get(CatalogProduct, UUID(selection["product_id"]))
        if product and product.quantity_kind == "count":
            base = (
                Fraction(line.quantity)
                * Fraction(selection["base_quantity"])
                / Fraction(item.quantity)
            )
            if base.denominator != 1:
                reject("Confirm a whole number of physical items")
        elif not product and decimal_quantity(
            line.quantity
        ) != item.quantity - confirmed(db, item.id):
            reject("Partial receipt requires known product measurement terms")
        if decimal_quantity(line.quantity) > remaining(db, item):
            reject("That quantity has already been confirmed or exceeds the order")
    row = ReceiptConfirmation(
        order_id=order.id,
        buyer_id=buyer_id,
        handover_id=proof.id,
        client_id=command.client_id,
        fingerprint=fingerprint,
        confirmed_at=now,
    )
    db.add(row)
    db.flush()
    for line in command.items:
        db.add(
            ReceiptItem(
                receipt_id=row.id,
                item_id=line.item_id,
                quantity=decimal_quantity(line.quantity),
            )
        )
    db.flush()
    review(db, order, row.id, "receipt", now=now)
    from api.modules.notifications.order_updates import publish

    publish(db, row)
    return row


def review_deadline(db, event, *, now=None):
    now = now or utcnow()
    order_id = UUID(event.refs["order_id"])
    proof_id = UUID(event.refs["handover_id"])
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        return
    proof = receipt_evidence(db, order.id)
    if not proof or proof.id != proof_id:
        return
    if proof.kind == "carrier_delivered" or uses_provider_release_request(db, order.id):
        # Previously persisted deadline events may still arrive after upgrade.
        return
    if now < proof.occurred_at + timedelta(days=3):
        raise ValueError("Release review is not due")
    review(db, order, proof.id, "deadline", now=now)
