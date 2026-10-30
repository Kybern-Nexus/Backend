"""Translate authenticated whole-order deadline intents into exact refund sources."""

from decimal import Decimal
from uuid import UUID, uuid5

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow

from . import cancellations, disputes, ledger, shipments
from .after_sales_settlement import retired
from .cancellation_models import (
    CancellationDecision,
    CancellationItem,
    RequestCancellation,
)
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .shipment_models import LifecycleEvent, OrderFulfilment

NAMESPACE = UUID("74b51172-de48-483d-ae5b-8f080abbd57c")


def ensure(db, order, *, now=None):
    now = now or utcnow()
    order = db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == order.id).with_for_update()
    )
    event = db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order.id,
            LifecycleEvent.kind == "cancel_requested",
        )
    )
    physical = db.get(OrderFulfilment, order.id)
    if (
        not event
        or event.occurred_at > now
        or not physical
        or physical.state == "dispatched"
        or not shipments.paid_scope(db, order)
    ):
        return None
    if db.scalar(
        select(LifecycleEvent.id).where(
            LifecycleEvent.order_id == order.id,
            LifecycleEvent.kind == "handover_verified",
        )
    ):
        return None
    from .retention_models import RetentionAcceptance

    for request in db.scalars(
        select(RequestCancellation).where(
            RequestCancellation.order_id == order.id,
            RequestCancellation.mode == "wait_for_seller",
        )
    ):
        decided = db.scalar(
            select(CancellationDecision.id).where(
                CancellationDecision.request_id == request.id
            )
        )
        accepted = db.scalar(
            select(RetentionAcceptance.id).where(
                RetentionAcceptance.request_id == request.id
            )
        )
        if not decided and not accepted:
            db.add(
                CancellationDecision(
                    request_id=request.id,
                    client_id=uuid5(NAMESPACE, str(event.id) + str(request.id)),
                    kind="buyer_cancelled",
                    occurred_at=now,
                )
            )
    db.flush()
    selected = []
    for item in db.scalars(
        select(LedgerItem)
        .where(LedgerItem.order_id == order.id)
        .order_by(LedgerItem.id)
    ):
        qty = (
            item.quantity
            - cancellations.held_quantity(db, item.id)
            - disputes.held_quantity(db, item.id)
            - retired(db, item.id, excluding_cancellations=True)
        )
        if qty > 0:
            selected.append((item.id, str(qty)))
    if not selected:
        return None
    fingerprint = ledger.digest(
        {"deadline_event": str(event.id), "items": [(str(i), q) for i, q in selected]}
    )
    client = uuid5(NAMESPACE, fingerprint)
    old = db.scalar(
        select(RequestCancellation).where(
            RequestCancellation.order_id == order.id,
            RequestCancellation.client_id == client,
        )
    )
    if old:
        return old
    row = RequestCancellation(
        order_id=order.id,
        buyer_id=order.buyer_id,
        client_id=client,
        fingerprint=fingerprint,
        mode="cancel_now",
        reason="Order cancellation after the preparation or collection deadline",
        requested_at=now,
        deadline_event_id=event.id,
    )
    db.add(row)
    db.flush()
    for ident, quantity in selected:
        db.add(
            CancellationItem(
                request_id=row.id, item_id=ident, quantity=Decimal(quantity)
            )
        )
    db.flush()
    return row
