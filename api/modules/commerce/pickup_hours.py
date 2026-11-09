"""Server-clock physical pickup boundary; online sales and delivery are separate."""

from zoneinfo import ZoneInfo

from api.v1.app.store.models.store_model import Store

ZONE = "Africa/Lagos"
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def configured(hours):
    from api.v1.app.store.schemas.requests.store import hours as validate

    try:
        validate(hours)
        return bool(any(slot is not None for slot in hours.values()))
    except (TypeError, ValueError, AttributeError):
        return False


def read(db, order, *, now):
    from sqlalchemy import select

    store = db.scalar(
        select(Store)
        .where(Store.id == order.store_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    hours = store.business_hours if store else {}
    return status(hours, now=now)


def status(hours, *, now):
    from api.v1.app.store.schemas.requests.store import hours as validate

    result = {
        "policy": "listed-hours-v1",
        "timezone": ZONE,
        "business_hours": hours or {},
        "state": "unknown",
        "closes_at": None,
    }
    if now.utcoffset() is None:
        return result
    try:
        validate(hours)
        local = now.astimezone(ZoneInfo(ZONE))
        day = DAYS[local.weekday()]
        if day not in hours:
            return result
        slot = hours[day]
        if slot is None:
            return {**result, "state": "closed"}
        if slot[0] <= local.strftime("%H:%M") < slot[1]:
            hour, minute = map(int, slot[1].split(":"))
            return {
                **result,
                "state": "open",
                "closes_at": local.replace(
                    hour=hour, minute=minute, second=0, microsecond=0
                ),
            }
        return {**result, "state": "closed"}
    except (ValueError, TypeError, AttributeError):
        return result
