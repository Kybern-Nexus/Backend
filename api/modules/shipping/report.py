"""Read-only operator tracking counts without customer or shipment identifiers."""

import json
from datetime import timedelta
from sqlalchemy import func, select
from api.infrastructure.jobs.models import utcnow
from api.modules.shipping import service
from api.modules.shipping.models import (
    ShippingBooking as Booking,
    ShippingTrackingCursor as Cursor,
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
        unmatched = db.scalar(
            select(func.count())
            .select_from(Intake)
            .where(Intake.scope == scope, Intake.state == "unmatched")
        )
    return {
        "enabled": True,
        "environment": service.provider_environment(config),
        "automatic_tracking_enabled": config.SHIPPING_TRACKING_ENABLED,
        "active_cursors": int(counts[0]),
        "reading": int(counts[1]),
        "delayed": int(counts[2]),
        "overdue": int(counts[3]),
        "unmatched_notifications": int(unmatched),
    }


if __name__ == "__main__":
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings

    print(json.dumps(report(SessionLocal, settings), indent=2))
