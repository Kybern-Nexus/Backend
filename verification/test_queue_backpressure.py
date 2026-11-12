"""Bounded real-broker backpressure, with only fixture-owned publications."""

import json
import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from kombu import Queue
from sqlalchemy import func, select, text

from api.infrastructure.jobs.models import InboxReceipt, OutboxEvent
from api.infrastructure.jobs.topology import queue_names
from verification.test_broker_delivery import broker, until  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.broker]


def test_sustained_arrivals_progress_in_critical_lane_then_drain(broker):  # noqa: F811
    factory, publisher, start, emit, complete, app, settings = broker
    names = queue_names(settings)
    start([names["notifications"]])
    start([names["critical"]])
    warm = emit()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, warm))
    until(lambda: complete(warm))
    notifications = [emit("notifications.email", {"delivery_id": uuid4()})]
    critical = []
    latencies = []
    ready_peak = 0
    started = time.monotonic()
    # Lock only the owned head event, preserving normal receipt/handler code.
    with factory.begin() as blocker:
        blocker.execute(
            select(OutboxEvent)
            .where(OutboxEvent.id == notifications[0])
            .with_for_update()
        ).scalar_one()
        holder = blocker.scalar(text("select pg_backend_pid()"))
        with factory() as db:
            publisher.publish(db.get(OutboxEvent, notifications[0]))

        def blocked():
            with factory() as db:
                return db.scalar(
                    text(
                        "select exists (select 1 from pg_stat_activity "
                        "where :holder=any(pg_blocking_pids(pid)))"
                    ),
                    {"holder": holder},
                )

        until(blocked)
        arrivals_started = time.monotonic()
        # Six successive bursts, targeting 0.5-second intervals, rather than a single
        # offline batch. Critical completion is observed during every burst.
        for cycle in range(6):
            due = arrivals_started + cycle * 0.5
            time.sleep(max(0, due - time.monotonic()))
            for _ in range(10):
                ident = emit("notifications.email", {"delivery_id": uuid4()})
                notifications.append(ident)
                with factory() as db:
                    publisher.publish(db.get(OutboxEvent, ident))
            sent = time.monotonic()
            ident = emit()
            critical.append(ident)
            with factory() as db:
                publisher.publish(db.get(OutboxEvent, ident))
            until(lambda ident=ident: complete(ident))
            latencies.append(time.monotonic() - sent)
            assert blocked(), "The notification head must remain blocked"
            with app.connection_for_write() as connection:
                ready = (
                    Queue(names["notifications"], channel=connection.default_channel)
                    .queue_declare(passive=True)
                    .message_count
                )
                ready_peak = max(ready_peak, ready)
                assert ready >= (cycle + 1) * 10
        arrival_seconds = time.monotonic() - arrivals_started
        assert not complete(notifications[0])
    released = time.monotonic()
    owned = notifications + critical + [warm]

    def drained():
        with factory() as db:
            return db.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.id.in_(owned), OutboxEvent.status == "completed")
            ) == len(owned)

    until(drained, timeout=40)
    drain_seconds = time.monotonic() - released
    with factory() as db:
        assert db.scalar(
            select(func.count())
            .select_from(InboxReceipt)
            .where(InboxReceipt.event_id.in_(owned))
        ) == len(owned)
        assert set(
            db.scalars(
                select(OutboxEvent.handler_attempts).where(OutboxEvent.id.in_(owned))
            )
        ) == {1}
    report = {
        "scenario": "six-paced-bursts-with-owned-notification-row-lock",
        "notification_events": len(notifications),
        "critical_events": len(critical),
        "warmup_events": 1,
        "arrival_seconds": round(arrival_seconds, 3),
        "notification_ready_peak": ready_peak,
        "critical_completion_seconds": [round(value, 3) for value in latencies],
        "completion_poll_seconds": 0.2,
        "drain_seconds": round(drain_seconds, 3),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "all_completed_once": True,
        "limitations": "Controlled consumer stall; scoped direct confirmed publication. Does not measure dispatcher throughput, broker saturation or production SLOs.",
    }
    destination = os.environ.get("QUEUE_BACKPRESSURE_REPORT")
    if destination:
        Path(destination).write_text(json.dumps(report, indent=2) + "\n")
