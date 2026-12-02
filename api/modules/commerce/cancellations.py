"""Order-serialized pre-dispatch cancellation intentions, with no money/stock effects."""

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog.precision import decimal_quantity, text
from .cancellation_models import (
    RequestCancellation,
    CancellationItem,
    CancellationDecision,
)
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipts import Confirm
from .ledger import digest
from .service import reject


class Request(Confirm):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Literal["cancel_now", "wait_for_seller"]
    reason: str = Field(min_length=3, max_length=500)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


def owned(db, buyer_id, order_id):
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == buyer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        reject("Order unavailable", 404)
    return order


def held_quantity(db, item_id):
    return db.scalar(
        select(func.coalesce(func.sum(CancellationItem.quantity), 0)).where(
            CancellationItem.item_id == item_id,
            func.commerce_cancellation_active(CancellationItem.request_id),
        )
    ) or Decimal(0)


def view(db, row, *, now=None):
    from . import revised_deals as retention

    now = now or utcnow()
    agreement = retention.accepted(db, row.id)
    proposal = retention.latest(db, row.id)
    decision = db.scalar(
        select(CancellationDecision).where(CancellationDecision.request_id == row.id)
    )
    cancelled = (
        row.mode == "cancel_now" or decision is not None or now >= row.wait_until
    )
    items = []
    for line, item in db.execute(
        select(CancellationItem, LedgerItem)
        .join(LedgerItem, LedgerItem.id == CancellationItem.item_id)
        .where(CancellationItem.request_id == row.id)
        .order_by(LedgerItem.id)
    ):
        selection = item.terms["selection"]
        items.append(
            {
                "item_id": str(item.id),
                "quantity": text(line.quantity),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
                "original_quantity": text(item.quantity),
                "original_paid_total_minor": item.paid_merchandise_minor,
            }
        )
    from .after_sales_models import AfterSaleSettlement

    refunded = bool(items) and all(
        db.scalar(
            select(AfterSaleSettlement.id).where(
                AfterSaleSettlement.source_kind == "cancellation",
                AfterSaleSettlement.source_id == row.id,
                AfterSaleSettlement.item_id == UUID(i["item_id"]),
            )
        )
        for i in items
    )
    return {
        "id": str(row.id),
        "mode": row.mode,
        "reason": row.reason,
        "requested_at": row.requested_at,
        "wait_until": row.wait_until,
        "state": "deal_accepted"
        if agreement
        else "refunded"
        if refunded
        else "refund_pending"
        if cancelled
        else "waiting_for_seller",
        "proposal": retention.public(db, proposal) if proposal else None,
        "acceptance": retention.public(db, agreement) if agreement else None,
        "items": items,
        "refund_completed": refunded,
        "stock_restored": False,
    }


def summary(db, order, *, now=None):
    from .after_sales_settlement import retired
    from .disputes import held_quantity as disputed_quantity
    from . import shipments
    from .shipment_models import OrderFulfilment, LifecycleEvent

    requests = [
        view(db, r, now=now)
        for r in db.scalars(
            select(RequestCancellation)
            .where(RequestCancellation.order_id == order.id)
            .order_by(RequestCancellation.requested_at, RequestCancellation.id)
        )
    ]
    row = db.get(OrderFulfilment, order.id)
    physical = db.scalar(
        select(LifecycleEvent.id)
        .where(
            LifecycleEvent.order_id == order.id,
            LifecycleEvent.kind.in_(["handover_verified", "cancel_requested"]),
        )
        .limit(1)
    )
    available = []
    physical_available = False
    for item in db.scalars(
        select(LedgerItem)
        .where(LedgerItem.order_id == order.id)
        .order_by(LedgerItem.id)
    ):
        selection = item.terms["selection"]
        cancelled_quantity = held_quantity(db, item.id)
        refunded_quantity = retired(db, item.id, excluding_cancellations=True)
        cancelled_quantity += refunded_quantity
        physical_available = physical_available or item.quantity > cancelled_quantity
        available.append(
            {
                "item_id": str(item.id),
                "quantity": text(item.quantity),
                "remaining_quantity": text(
                    item.quantity - cancelled_quantity - disputed_quantity(db, item.id)
                ),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
            }
        )
    return {
        "requests": requests,
        "packing_paused": bool(requests) and not physical_available,
        "dispatch_paused": any(r["state"] == "waiting_for_seller" for r in requests)
        or (bool(requests) and not physical_available),
        "available_items": available,
        "can_request": bool(
            row
            and row.state != "dispatched"
            and not physical
            and shipments.paid_scope(db, order)
            and any(decimal_quantity(i["remaining_quantity"]) > 0 for i in available)
        ),
        "limitation": "affected_quantities_only",
        "refund_execution_pending": any(
            r["state"] == "refund_pending"
            or (
                r["state"] == "deal_accepted"
                and not r["acceptance"]["refund_completed"]
            )
            for r in requests
        ),
    }


@observed("cancellation.request")
def request(db, buyer_id, order_id, command, *, now=None):
    from . import shipments

    now = now or utcnow()
    order = owned(db, buyer_id, order_id)
    payload = command.model_dump(mode="json")
    payload["items"].sort(key=lambda i: i["item_id"])
    fingerprint = digest(payload)
    old = db.scalar(
        select(RequestCancellation).where(
            RequestCancellation.order_id == order.id,
            RequestCancellation.client_id == command.client_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This cancellation request changed")
        return view(db, old, now=now)
    tracking = shipments.view(db, order, now=now)
    if (
        not tracking
        or tracking["payment_blocked"]
        or not shipments.paid_scope(db, order)
    ):
        reject("A verified paid order without payment recovery is required")
    if tracking["state"] == "dispatched" or tracking["handover_verified"]:
        reject(
            "These items have left the store. Delivery-stop or return handling is required."
        )
    if tracking["cancellation_requested"]:
        reject("Cancellation is already pending for this order")
    if now < tracking["paid_at"]:
        reject("Cancellation cannot precede payment")
    previous_time = db.scalar(
        select(func.max(RequestCancellation.requested_at)).where(
            RequestCancellation.order_id == order.id
        )
    )
    if previous_time and now < previous_time:
        reject("Cancellation cannot precede its recorded history")
    from .shipment_models import FulfilmentEvent, LifecycleEvent

    for model in [FulfilmentEvent, LifecycleEvent]:
        latest = db.scalar(
            select(func.max(model.occurred_at)).where(model.order_id == order.id)
        )
        if latest and now < latest:
            reject("Cancellation cannot precede fulfilment history")
    if (
        db.scalar(
            select(func.count(RequestCancellation.id)).where(
                RequestCancellation.order_id == order.id
            )
        )
        >= 100
    ):
        reject("Too many cancellation requests for this order. Contact support.")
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
        if not item:
            reject("Cancellation item unavailable", 404)
        qty = decimal_quantity(line.quantity)
        from .disputes import held_quantity as disputed_quantity

        from .after_sales_settlement import retired

        if qty > item.quantity - held_quantity(db, item.id) - retired(
            db, item.id, excluding_cancellations=True
        ) - disputed_quantity(db, item.id):
            reject(
                "That quantity already has a cancellation request or exceeds the order"
            )
        selection = item.terms["selection"]
        product = db.get(CatalogProduct, UUID(selection["product_id"]))
        if product and product.quantity_kind == "count":
            base = (
                Fraction(qty)
                * Fraction(selection["base_quantity"])
                / Fraction(item.quantity)
            )
            if base.denominator != 1:
                reject("Cancel a whole number of physical items")
        elif not product and qty != item.quantity:
            reject("Partial cancellation requires known product measurement terms")
    row = RequestCancellation(
        order_id=order.id,
        buyer_id=buyer_id,
        client_id=command.client_id,
        fingerprint=fingerprint,
        mode=command.mode,
        reason=command.reason,
        requested_at=now,
        wait_until=now + timedelta(hours=24)
        if command.mode == "wait_for_seller"
        else None,
    )
    db.add(row)
    db.flush()
    db.add_all(
        [
            CancellationItem(
                request_id=row.id,
                item_id=i.item_id,
                quantity=decimal_quantity(i.quantity),
            )
            for i in command.items
        ]
    )
    if row.wait_until:
        jobs.schedule(
            db,
            "commerce.cancellation.expire",
            {"order_id": order.id, "request_id": row.id},
            row.wait_until,
        )
    # The request is the durable merchant-visible awareness record. E-05 owns
    # external delivery; never enqueue a pretend notification handler.
    db.flush()
    result = view(db, row, now=now)
    if result["state"] == "refund_pending":
        from api.modules.shipping.cancellation import wake_order

        wake_order(db, order, now)
    return result


@observed("cancellation.end_wait")
def end_wait(db, buyer_id, order_id, request_id, command, *, now=None):
    from .revised_deals import accepted

    now = now or utcnow()
    order = owned(db, buyer_id, order_id)
    row = db.scalar(
        select(RequestCancellation).where(
            RequestCancellation.id == request_id,
            RequestCancellation.order_id == order.id,
        )
    )
    if not row:
        reject("Cancellation request unavailable", 404)
    if accepted(db, row.id):
        reject(
            "A revised price was accepted. Start a new request for any further cancellation."
        )
    old = db.scalar(
        select(CancellationDecision).where(CancellationDecision.request_id == row.id)
    )
    if old:
        return view(db, row, now=now)
    if row.mode != "wait_for_seller":
        reject("This request is already proceeding to cancellation")
    if now < row.requested_at:
        reject("A cancellation decision cannot precede the request")
    db.add(
        CancellationDecision(
            request_id=row.id,
            client_id=command.client_id,
            kind="buyer_cancelled",
            occurred_at=now,
        )
    )
    db.flush()
    result = view(db, row, now=now)
    if result["state"] == "refund_pending":
        from api.modules.shipping.cancellation import wake_order

        wake_order(db, order, now)
    return result


@observed("cancellation.expire")
def expire(db, event, *, now=None):
    from .revised_deals import accepted

    now = now or utcnow()
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == UUID(event.refs["order_id"]))
        .with_for_update()
    )
    if not order:
        return
    row = db.scalar(
        select(RequestCancellation).where(
            RequestCancellation.id == UUID(event.refs["request_id"]),
            RequestCancellation.order_id == order.id,
        )
    )
    if not row or not row.wait_until:
        return
    if now < row.wait_until:
        raise ValueError("Cancellation wait has not expired")
    if accepted(db, row.id):
        return
    if not db.scalar(
        select(CancellationDecision.id).where(CancellationDecision.request_id == row.id)
    ):
        db.add(
            CancellationDecision(
                request_id=row.id,
                client_id=event.id,
                kind="wait_expired",
                occurred_at=now,
            )
        )
        db.flush()
        from api.modules.shipping.cancellation import wake_order

        wake_order(db, order, now)
