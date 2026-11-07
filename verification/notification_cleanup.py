"""Remove only notification work owned by synthetic negotiation fixtures."""

from uuid import uuid5

from sqlalchemy import delete, select

from api.infrastructure.jobs.models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
)
from api.modules.notifications.events import SOURCE_EVENTS
from api.modules.notifications.models import EmailDelivery, PushDelivery
from api.v1.app.notifications.notification_model import Notification


def cleanup(db, negotiation_ids):
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type.in_(SOURCE_EVENTS),
            PersistedDeadline.refs["negotiation_id"].astext.in_(
                [str(x) for x in negotiation_ids]
            ),
        )
    )
    sources = list(
        db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type.in_(SOURCE_EVENTS),
                OutboxEvent.refs["negotiation_id"].astext.in_(
                    [str(x) for x in negotiation_ids]
                ),
            )
        )
    )
    if not sources:
        return
    cleanup_sources(db, sources)


def cleanup_sources(db, sources):
    rows = list(
        db.scalars(select(EmailDelivery).where(EmailDelivery.event_id.in_(sources)))
    )
    push_rows = list(
        db.scalars(select(PushDelivery).where(PushDelivery.event_id.in_(sources)))
    )
    delivery_ids = [str(row.id) for row in rows + push_rows]
    db.execute(
        delete(Notification).where(
            Notification.id.in_(
                [uuid5(row.event_id, f"in_app:{row.user_id}") for row in rows]
            )
        )
    )
    children = list(
        db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type.in_(
                    ["notifications.email", "notifications.push"]
                ),
                OutboxEvent.refs["delivery_id"].astext.in_(delivery_ids),
            )
        )
    )
    dead = list(
        db.scalars(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "system.dead_letter",
                OutboxEvent.refs["original_event_id"].astext.in_(
                    [str(x) for x in sources + children]
                ),
            )
        )
    )
    ids = sources + children + dead
    db.execute(
        delete(PersistedDeadline).where(
            PersistedDeadline.event_type.in_(
                ["notifications.email", "notifications.push"]
            ),
            PersistedDeadline.refs["delivery_id"].astext.in_(delivery_ids),
        )
    )
    db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
    db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(ids)))
    db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))
