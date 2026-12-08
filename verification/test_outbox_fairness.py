"""Real SQL lane partitioning and independent publisher progress under a blocked lane."""

# ruff: noqa: F811 - imported pytest fixture is named by test parameters

import time
from datetime import timedelta
from threading import Event

import pytest

from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.jobs.publication import LanePublishers
from api.infrastructure.jobs.routing import LANES, event_lane
from api.infrastructure.jobs.service import publish_due
from verification.test_durable_jobs import (  # noqa: F401
    Publisher,
    emit,
    work,
    isolate_retained_work,
)

pytestmark = pytest.mark.integration


def until(check):
    end = time.monotonic() + 4
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("Publication did not progress within the local test window")


@pytest.mark.parametrize(
    "kind",
    [
        "dialogue.respond",
        "notifications.email",
        "catalog.project",
        "commerce.receipt.remind_first",
        "commerce.receipt.remindx",
        "catalog.project_extra",
        "system.health",
        "system.dead_letter",
    ],
)
def test_sql_lane_selection_matches_broker_routing_without_overlap(
    work, controlled_clock, kind
):
    now = controlled_clock.now()
    ident = emit(work, now, event_type=kind)
    publisher = Publisher()
    lane = event_lane(kind)
    for other in LANES:
        if other != lane:
            assert publish_due(work[0], publisher, now=now, lane=other, limit=1) == 0
    assert publish_due(work[0], publisher, now=now, lane=lane, limit=1) == 1
    assert publisher.ids == [ident]


@pytest.mark.parametrize(
    "backlog_kind,lane",
    [("notifications.email", "notifications"), ("system.dead_letter", "dead_letter")],
)
def test_older_notification_backlog_does_not_consume_critical_batch(
    work, controlled_clock, backlog_kind, lane
):
    now = controlled_clock.now()
    old = [
        emit(
            work,
            now - timedelta(minutes=1) + timedelta(microseconds=i),
            event_type=backlog_kind,
        )
        for i in range(40)
    ]
    critical = emit(work, now, event_type="system.health")
    publisher = Publisher()
    assert publish_due(work[0], publisher, now=now, lane="critical", limit=1) == 1
    assert publisher.ids == [critical]
    assert publish_due(work[0], publisher, now=now, lane=lane, limit=2) == 2
    assert publisher.ids == [critical, *old[:2]]


def test_blocked_notification_confirm_does_not_delay_next_critical_batch(work):
    from api.infrastructure.jobs.models import utcnow

    blocked, release = Event(), Event()
    slow = emit(work, utcnow(), event_type="notifications.email")
    first = emit(work, utcnow(), event_type="system.health")

    class DelayedPublisher(Publisher):
        def publish(self, event):
            if event.id == slow:
                blocked.set()
                assert release.wait(10), "Test did not release its owned publisher"
            super().publish(event)

    def published(ident):
        with work[0]() as db:
            return db.get(OutboxEvent, ident).status == "published"

    lanes = LanePublishers(
        work[0], DelayedPublisher(), batch_size=1, poll_seconds=0.01
    ).start()
    try:
        assert blocked.wait(4)
        until(lambda: published(first))
        second = emit(work, utcnow(), event_type="system.health")
        until(lambda: published(second))
        assert not release.is_set() and not published(slow)
        release.set()
        until(lambda: published(slow))
    finally:
        release.set()
        assert lanes.close(), (
            "Owned publisher threads must finish before fixture cleanup"
        )


def test_invalid_lane_and_stopped_batch_cannot_open_a_database_session():
    def forbidden():
        raise AssertionError("Should not touch the database")

    with pytest.raises(ValueError, match="Unknown"):
        publish_due(forbidden, Publisher(), lane="invalid")
    assert (
        publish_due(forbidden, Publisher(), lane="critical", should_stop=lambda: True)
        == 0
    )


def test_dispatcher_health_requires_every_publication_lane(monkeypatch, tmp_path):
    import os
    import sys

    from api.infrastructure.jobs import pump

    base = tmp_path / "heartbeat"
    monkeypatch.setattr(pump, "HEARTBEAT", base)
    monkeypatch.setattr(pump.settings, "OUTBOX_POLL_SECONDS", 1)
    monkeypatch.setattr(sys, "argv", ["pump", "--health"])

    def health(expected):
        with pytest.raises(SystemExit) as result:
            pump.main()
        assert result.value.code == expected

    health(1)
    base.touch()
    for lane in LANES:
        base.with_name(base.name + "-" + lane).touch()
    health(0)
    path = base.with_name(base.name + "-notifications")
    stale = time.time() - 120
    os.utime(path, (stale, stale))
    health(1)
