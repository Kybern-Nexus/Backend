"""Durable review-reminder intents; E-05 owns delivery, never financial authority."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import PersistedDeadline, utcnow
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import text

from . import receipts, shipments
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipt_models import ReceiptReminder
from .shipment_models import LifecycleEvent


def _proof(db, order_id):
    """Verified handover, else carrier/rider-reported local delivery evidence."""
    proof = receipts.handover(db, order_id)
    if proof is not None:
        return proof
    return db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order_id,
            LifecycleEvent.kind == "carrier_delivered",
        )
    )

HOURS = {"commerce.receipt.remind_first": 24, "commerce.receipt.remind_final": 48}


def schedule(db, proof):
    for kind, hours in HOURS.items():
        old = db.scalar(
            select(PersistedDeadline.id).where(
                PersistedDeadline.event_type == kind,
                PersistedDeadline.refs["handover_id"].astext == str(proof.id),
            )
        )
        if not old:
            jobs.schedule(
                db,
                kind,
                {"order_id": proof.order_id, "handover_id": proof.id},
                proof.occurred_at + timedelta(hours=hours),
            )


@observed("receipt.remind")
def record(db, event, *, now=None):
    now = now or utcnow()
    hours = HOURS[event.event_type]
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == UUID(event.refs["order_id"]))
        .with_for_update()
    )
    if not order:
        return
    proof = _proof(db, order.id)
    if not proof or str(proof.id) != event.refs["handover_id"]:
        return
    due = proof.occurred_at + timedelta(hours=hours)
    if now < due:
        raise ValueError("Receipt reminder is not due")
    if db.scalar(
        select(ReceiptReminder.id).where(
            ReceiptReminder.handover_id == proof.id, ReceiptReminder.stage == hours
        )
    ):
        return
    tracked = shipments.view(db, order, now=now)
    remaining = [
        {
            "item_id": str(item.id),
            "quantity": text(receipts.remaining(db, item)),
        }
        for item in db.scalars(
            select(LedgerItem).where(LedgerItem.order_id == order.id)
        )
        if receipts.remaining(db, item) > 0
    ]
    reason = None
    if now >= proof.occurred_at + timedelta(hours=72):
        reason = "window_elapsed"
    elif not tracked or tracked["payment_blocked"] or tracked["cancellation_requested"]:
        reason = "order_blocked"
    elif not remaining:
        reason = "no_pending_items"
    row = ReceiptReminder(
        order_id=order.id,
        buyer_id=order.buyer_id,
        handover_id=proof.id,
        stage=hours,
        due_at=due,
        confirmation_due_at=proof.occurred_at + timedelta(hours=72),
        state="suppressed" if reason else "awaiting_notifications",
        reason=reason,
        items=remaining,
        recorded_at=now,
    )
    db.add(row)
    db.flush()
    if not reason:
        from api.modules.notifications.reminders import publish

        publish(db, row, now=now)
