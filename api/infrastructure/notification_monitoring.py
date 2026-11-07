"""Bounded, read-only notification health; no destinations or message content."""

from time import perf_counter

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from api.infrastructure import telemetry
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.notifications.events import SOURCE_EVENTS
from api.modules.notifications.models import EmailDelivery, PushDelivery

STATES = ("queued", "running", "failed", "uncertain", "expired_lease")
BUCKETS = tuple(
    (channel, state) for channel in ("email", "push") for state in STATES
) + tuple(("source", state) for state in ("pending", "published", "dead"))


def snapshot(db, *, now=None):
    now = now or utcnow()
    values = {}
    for channel, model in (
        ("email", EmailDelivery),
        ("push", PushDelivery),
        ("source", OutboxEvent),
    ):
        states = STATES if channel != "source" else ("pending", "published", "dead")
        columns = []
        for state in states:
            condition = (
                (model.state == "running") & (model.lease_until <= now)
                if state == "expired_lease"
                else ((model.status if channel == "source" else model.state) == state)
            )
            timestamp = (
                model.available_at
                if state in {"queued", "pending", "published"}
                else model.lease_until
                if state == "expired_lease"
                else model.created_at
                if channel == "source"
                else model.updated_at
            )
            columns.extend(
                [func.count().filter(condition), func.min(timestamp).filter(condition)]
            )
        query = select(*columns).select_from(model)
        if channel == "source":
            query = query.where(model.event_type.in_(SOURCE_EVENTS))
        row = db.execute(query).one()
        for index, state in enumerate(states):
            values[channel, state] = (
                int(row[index * 2]),
                max(0, (now - row[index * 2 + 1]).total_seconds())
                if row[index * 2 + 1]
                else 0,
            )
    return values


def refresh(factory, runtime, *, timeout_ms):
    if runtime is None:
        return False
    if type(timeout_ms) is not int or not 50 <= timeout_ms <= 10000:
        raise ValueError("Bounded query timeout required")
    started, outcome = perf_counter(), "failed"
    try:
        with telemetry.span("notifications.collect"), factory.begin() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(
                text("SELECT set_config('statement_timeout', :timeout, true)"),
                {"timeout": str(timeout_ms)},
            )
            values = snapshot(db)
        runtime.notification_work = values
        runtime.notification_collection_ok = True
        runtime.notification_updated_at = perf_counter()
        outcome = "completed"
        return True
    except (
        SQLAlchemyError,
        RuntimeError,
        LookupError,
        ValueError,
        TypeError,
        AttributeError,
        ImportError,
    ):
        runtime.notification_collection_ok = False
        return False
    finally:
        telemetry.observe("notifications.collect", outcome, perf_counter() - started)
