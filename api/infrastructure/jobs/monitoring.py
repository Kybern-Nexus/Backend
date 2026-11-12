"""Bounded, aggregate-only outbox observations using the publication routing policy."""

import logging
import time

from sqlalchemy import case, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from .models import OutboxEvent, utcnow
from .routing import LANES, lane_condition

STATES = ("pending", "published", "dead")


def collect(factory, *, now=None, timeout_ms=1000):
    if type(timeout_ms) is not int or not 10 <= timeout_ms <= 10000:
        raise ValueError("Invalid outbox metrics query timeout")
    now = now or utcnow()
    lane = case(
        *(
            (lane_condition(OutboxEvent.event_type, name), name)
            for name in LANES
            if name != "critical"
        ),
        else_="critical",
    )
    due = (OutboxEvent.status.in_(["pending", "published"])) & (
        OutboxEvent.available_at <= now
    )
    with factory() as db:
        db.execute(
            text("SELECT set_config('statement_timeout', :value, true)"),
            {"value": str(timeout_ms)},
        )
        rows = db.execute(
            select(
                lane,
                OutboxEvent.status,
                func.count(),
                func.min(OutboxEvent.available_at).filter(due),
            )
            .where(OutboxEvent.status.in_(STATES))
            .group_by(lane, OutboxEvent.status)
        ).all()
    result = {
        name: {**dict.fromkeys(STATES, 0), "oldest_due_seconds": 0} for name in LANES
    }
    for name, state, count, oldest in rows:
        result[name][state] = count
        if oldest:
            result[name]["oldest_due_seconds"] = max(
                result[name]["oldest_due_seconds"],
                max(0, (now - oldest).total_seconds()),
            )
    return result


def refresh(factory, runtime, *, timeout_ms=1000):
    try:
        lanes = collect(factory, timeout_ms=timeout_ms)
    except SQLAlchemyError as error:
        logging.getLogger(__name__).warning(
            "Outbox metrics collection failed: %s", type(error).__name__
        )
        previous = getattr(runtime, "outbox_work", {})
        runtime.outbox_work = {**previous, "collection_ok": False}
        return False
    runtime.backlog = {
        **{state: sum(lanes[name][state] for name in LANES) for state in STATES},
        "oldest_due_seconds": max(lanes[name]["oldest_due_seconds"] for name in LANES),
    }
    runtime.outbox_work = {
        "lanes": lanes,
        "collection_ok": True,
        "updated_at": time.time(),
    }
    return True
