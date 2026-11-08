"""Database-only preparation; broker messages contain references, never chat."""

from datetime import timedelta
from sqlalchemy import select, or_
from api.infrastructure.jobs.models import PersistedDeadline, utcnow
from api.infrastructure.jobs.service import (
    enqueue,
    schedule,
    cancel_deadline,
    PermanentWorkError,
)
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.v1.utils.config import settings
from .models import Turn


def enabled():
    return (
        settings.PRICEPAL_MODEL_CHAT_ENABLED
        and settings.PRICEPAL_MODEL_PROVIDER != "disabled"
        and bool(settings.PRICEPAL_MODEL_API_KEY.get_secret_value())
    )


def recovery(db, turn, due):
    existing = (
        db.get(PersistedDeadline, turn.recovery_deadline_id)
        if turn.recovery_deadline_id
        else None
    )
    if existing and existing.status == "pending" and existing.due_at >= due:
        return
    if existing:
        cancel_deadline(db, existing.id)
    row = schedule(db, "dialogue.recover", {"message_id": turn.message_id}, due)
    turn.recovery_deadline_id = row.id


def queue_message(db, message, conv, store):
    if not enabled() or message.author_kind != "buyer" or not message.negotiation_id:
        return
    neg = db.get(NegotiationSession, message.negotiation_id)
    if not conversations.can_act(db, neg, store):
        return
    if db.get(Turn, message.id):
        return
    db.refresh(conv, attribute_names=["message_version"])
    turn = Turn(
        message_id=message.id,
        negotiation_id=neg.id,
        buyer_id=conv.buyer_id,
        queued_epoch=neg.epoch,
        queued_activity=conversations.participants.version(db, conv),
        state="queued",
        created_at=utcnow(),
    )
    db.add(turn)
    enqueue(db, "dialogue.respond", {"message_id": message.id})
    recovery(
        db,
        turn,
        utcnow() + timedelta(seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS + 30),
    )
    db.flush()


def accept_event(db, event):
    # Handler is intentionally database-only. Inference happens after consume()
    # commits, and the durable invocation ledger prevents billable redelivery.
    if set(event.refs) != {"message_id"}:
        raise PermanentWorkError("Invalid dialogue reference")


def cancel_recovery(db, turn):
    if turn.recovery_deadline_id:
        cancel_deadline(db, turn.recovery_deadline_id)


def public_turns(db, message_ids):
    rows = db.scalars(
        select(Turn).where(
            or_(
                Turn.message_id.in_(message_ids),
                Turn.response_message_id.in_(message_ids),
            )
        )
    )
    result = {}
    for row in rows:
        result[str(row.message_id)] = {"assistant_status": row.state}
        if row.response_message_id:
            result[str(row.response_message_id)] = {"assistant_action": row.action}
    return result
