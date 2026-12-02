"""Read-only operator tracking counts without customer or shipment identifiers."""

import json
from datetime import timedelta

from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.modules.shipping import service
from api.modules.shipping.models import (
    ShippingBooking as Booking,
)
from api.modules.shipping.models import (
    ShippingCancellation as Cancellation,
)
from api.modules.shipping.models import (
    ShippingTrackingCursor as Cursor,
)
from api.modules.shipping.models import (
    ShippingWebhookIntake as Intake,
)


def report(factory, config):
    if not config.SHIPPING_ENABLED:
        return {"enabled": False}
    service.configure(config)
    now, scope = utcnow(), service.scope(config)
    with factory() as db:
        counts = db.execute(
            select(
                func.count(),
                func.count().filter(Cursor.state == "reading"),
                func.count().filter(Cursor.failures > 0),
                func.count().filter(
                    (Cursor.due_at < now)
                    & (Cursor.lease_until.is_(None) | (Cursor.lease_until < now))
                ),
            )
            .select_from(Cursor)
            .join(Booking)
            .where(
                Booking.scope == scope,
                Booking.created_at
                >= now - timedelta(seconds=config.SHIPPING_TRACKING_WINDOW_SECONDS),
            )
        ).one()
        cancellations = db.execute(
            select(Cancellation.state, Cancellation.reason, func.count())
            .where(Cancellation.scope == scope)
            .group_by(Cancellation.state, Cancellation.reason)
            .order_by(Cancellation.state, Cancellation.reason)
        ).all()
        notifications = db.execute(
            select(
                Intake.state,
                func.count(),
                func.sum(Intake.duplicates),
                func.max(Intake.received_at),
                func.max(Intake.last_seen_at),
            )
            .where(Intake.scope == scope)
            .group_by(Intake.state)
            .order_by(Intake.state)
        ).all()
    return {
        "enabled": True,
        "server_utc": now.isoformat(),
        "environment": service.provider_environment(config),
        "automatic_tracking_enabled": config.SHIPPING_TRACKING_ENABLED,
        "active_cursors": int(counts[0]),
        "reading": int(counts[1]),
        "delayed": int(counts[2]),
        "overdue": int(counts[3]),
        "unmatched_notifications": sum(
            int(count)
            for state, count, _, _, _ in notifications
            if state == "unmatched"
        ),
        "cancellation_states": [
            {"state": state, "reason": reason, "records": int(count)}
            for state, reason, count in cancellations
        ],
        "notification_states": [
            {
                "state": state,
                "records": int(count),
                "duplicate_deliveries": int(duplicates),
                "latest_received_at": received.isoformat(),
                "latest_seen_at": seen.isoformat(),
            }
            for state, count, duplicates, received, seen in notifications
        ],
    }


if __name__ == "__main__":
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings

    print(json.dumps(report(SessionLocal, settings), indent=2))
