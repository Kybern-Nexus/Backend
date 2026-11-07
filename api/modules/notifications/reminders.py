"""Receipt-review notification intents; no authority to confirm receipt or release money."""

from uuid import UUID, uuid5

from sqlalchemy import String, cast, exists, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.commerce import receipts, shipments
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.receipt_models import ReceiptReminder

EVENT = "notifications.receipt_reminder"


def publish(db, reminder, *, now=None):
    if reminder.state != "awaiting_notifications":
        return None
    ident = uuid5(reminder.id, EVENT)
    existing = db.get(OutboxEvent, ident)
    if existing:
        return existing
    event = jobs.enqueue(
        db,
        EVENT,
        {"reminder_id": reminder.id, "order_id": reminder.order_id},
        event_id=ident,
        now=now,
    )
    db.flush()
    return event


def context(db, event, now):
    reminder = db.get(ReceiptReminder, UUID(event.refs["reminder_id"]))
    if (
        not reminder
        or reminder.state != "awaiting_notifications"
        or str(reminder.order_id) != event.refs.get("order_id")
    ):
        return None
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == reminder.order_id)
        .with_for_update()
    )
    if not order or order.buyer_id != reminder.buyer_id:
        return None
    proof = receipts.handover(db, order.id)
    if (
        not proof
        or proof.id != reminder.handover_id
        or now < reminder.due_at
        or now >= reminder.confirmation_due_at
    ):
        return None
    tracked = shipments.view(db, order, now=now)
    if not tracked or tracked["payment_blocked"] or tracked["cancellation_requested"]:
        return None
    if not any(
        receipts.remaining(db, item) > 0
        for item in db.scalars(
            select(LedgerItem).where(LedgerItem.order_id == order.id)
        )
    ):
        return None
    return (
        [order.buyer_id],
        "Review your received order"
        if reminder.stage == 24
        else "Order receipt review reminder",
        "Please review the items marked as received. Confirm only what you have received; report any problem from the order.",
        f"/orders/{order.id}",
    )


def pending(db, *, limit=100, apply=False, now=None):
    if not 1 <= limit <= 1000:
        raise ValueError("Use a batch size between 1 and 1000")
    now = now or utcnow()
    already = exists(
        select(OutboxEvent.id).where(
            OutboxEvent.event_type == EVENT,
            OutboxEvent.refs["reminder_id"].astext == cast(ReceiptReminder.id, String),
        )
    )
    query = (
        select(ReceiptReminder)
        .where(
            ReceiptReminder.state == "awaiting_notifications",
            ReceiptReminder.due_at <= now,
            ReceiptReminder.confirmation_due_at > now,
            ~already,
        )
        .order_by(ReceiptReminder.due_at, ReceiptReminder.id)
        .limit(limit)
    )
    if apply:
        query = query.with_for_update(skip_locked=True)
    rows = list(db.scalars(query))
    if apply:
        for row in rows:
            publish(db, row, now=now)
    return {
        "eligible_intents": len(rows),
        "queued": len(rows) if apply else 0,
        "dry_run": not apply,
    }


def main():
    import argparse
    import json

    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal

    parser = argparse.ArgumentParser(
        description="Recover pending receipt reminder intents; dry-run by default."
    )
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        result = pending(db, limit=args.limit, apply=args.apply)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
