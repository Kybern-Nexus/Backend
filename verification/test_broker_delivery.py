"""Real publisher confirms, durable offline delivery, worker restart and DLQ."""

import os
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from uuid import uuid4

import pytest
from kombu import Queue
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs.models import InboxReceipt, OutboxEvent
from api.infrastructure.jobs.service import enqueue, publish_due, utcnow
from api.v1.database import registry  # noqa: F401 - register worker metadata
from api.v1.database.db import engine

pytestmark = [pytest.mark.integration, pytest.mark.broker]


def until(check, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.2)
    raise AssertionError("Isolated broker operation did not complete in time")


@pytest.fixture
def broker():
    from api.infrastructure.jobs.broker import ConfirmedPublisher
    from api.infrastructure.worker import app, settings

    assert settings.TASK_QUEUE.startswith("verify.tasks.")
    assert settings.DEAD_LETTER_QUEUE.startswith("verify.dead.")
    assert engine.url.database == "backend_verify"
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    ids = set()
    workers = []
    logs = []

    def start(queue_names=None):
        from api.infrastructure.jobs.topology import queue_names as configured_queues

        worker_hostname = "verify-" + uuid4().hex + "@local"
        log = tempfile.TemporaryFile()
        logs.append(log)
        child = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "api.infrastructure.worker:app",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--queues="
                + ",".join(queue_names or configured_queues(settings).values()),
                "--hostname=" + worker_hostname,
                "--loglevel=WARNING",
                "--without-gossip",
                "--without-mingle",
            ],
            env=dict(os.environ),
            stdout=log,
            stderr=log,
        )
        workers.append(child)
        until(
            lambda: bool(app.control.ping(destination=[worker_hostname], timeout=0.5))
        )
        return child

    def emit(event_type="system.health", refs=None):
        ident = uuid4()
        ids.add(ident)
        with factory.begin() as db:
            enqueue(db, event_type, refs or {}, event_id=ident)
        return ident

    def complete(ident):
        with factory() as db:
            return db.get(OutboxEvent, ident).status == "completed"

    from api.infrastructure.jobs.topology import queues, task_queues

    with app.connection_for_write() as connection:
        _, dead = queues(settings)
        dead(connection.default_channel).declare()
        for task in task_queues(settings):
            task(connection.default_channel).declare()

    try:
        yield (
            factory,
            ConfirmedPublisher(app, settings),
            start,
            emit,
            complete,
            app,
            settings,
        )
    finally:
        for child in workers:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
        for log in logs:
            log.close()
        with factory.begin() as db:
            for row in db.execute(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "system.dead_letter"
                )
            ).scalars():
                if row.refs.get("original_event_id") in {str(x) for x in ids}:
                    ids.add(row.id)
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))
        with app.connection_for_write() as connection:
            from api.infrastructure.jobs.topology import queue_names

            for name in [*queue_names(settings).values(), settings.DEAD_LETTER_QUEUE]:
                Queue(name, channel=connection.default_channel).delete(
                    if_unused=False, if_empty=False
                )


def test_confirmed_publication_survives_offline_worker_and_restart(broker):
    factory, publisher, start, emit, complete, app, settings = broker
    first = emit()
    assert publish_due(factory, publisher, limit=1) == 1
    with factory() as db:
        assert db.get(OutboxEvent, first).status == "published"
    child = start()
    until(lambda: complete(first))
    child.kill()
    child.wait(timeout=5)
    second = emit()
    publish_due(factory, publisher, limit=1)
    start()
    until(lambda: complete(second))
    # Re-send a completed event ID as a real broker duplicate; receipt remains unique.
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, first))
    until(lambda: bool(app.control.ping(timeout=0.5)))
    with factory() as db:
        assert db.get(InboxReceipt, first) is not None
        assert db.get(OutboxEvent, first).handler_attempts == 1


def test_confirmed_but_unrecorded_publication_recovers(broker):
    factory, publisher, start, emit, complete, app, settings = broker
    ident = emit()

    from sqlalchemy import event
    from sqlalchemy.orm import Session

    class InterruptedCommit(Session):
        pass

    @event.listens_for(InterruptedCommit, "before_commit")
    def interrupt(session):
        raise RuntimeError("simulated process loss before commit")

    interrupted_factory = sessionmaker(bind=engine, class_=InterruptedCommit)
    with pytest.raises(RuntimeError):
        publish_due(
            interrupted_factory, publisher, limit=1
        )  # Rabbit confirms, DB commit aborts
    with factory() as db:
        row = db.get(OutboxEvent, ident)
        assert row.status == "pending" and row.publish_attempts == 0
    # A replacement dispatcher re-publishes the same ID, not another logical event.
    publish_due(factory, publisher, limit=1, now=utcnow() + timedelta(seconds=3))
    start()
    until(lambda: complete(ident))
    with factory() as db:
        assert db.get(OutboxEvent, ident).handler_attempts == 1


def test_unknown_handler_reaches_durable_dead_letter_queue(broker):
    factory, publisher, start, emit, complete, app, settings = broker
    ident = emit("unregistered.synthetic")
    publish_due(factory, publisher, limit=1)
    start()

    def dead():
        with factory() as db:
            return db.get(OutboxEvent, ident).status == "dead"

    until(dead)
    publish_due(factory, publisher, limit=1)
    with app.connection_for_write() as connection:
        queue = Queue(settings.DEAD_LETTER_QUEUE, channel=connection.default_channel)
        message = queue.get(no_ack=False)
        assert message is not None
        assert message.payload["original_event_id"] == str(ident)
        message.ack()


def test_malformed_task_is_rejected_to_native_dlq(broker):
    factory, publisher, start, emit, complete, app, settings = broker
    start()
    app.send_task(
        "martsplaza.execute",
        args=["malformed-synthetic-event-id"],
        queue=settings.TASK_QUEUE,
        retry=False,
    )
    with app.connection_for_write() as connection:
        queue = Queue(settings.DEAD_LETTER_QUEUE, channel=connection.default_channel)
        messages = []

        def arrived():
            message = queue.get(no_ack=False)
            if message is not None:
                messages.append(message)
                return True
            return False

        until(arrived)
        assert messages[0].payload[0] == ["malformed-synthetic-event-id"]
        messages[0].ack()


def test_offline_backlog_drains_and_duplicate_burst_has_one_receipt_per_event(broker):
    """Bounded backlog recovery, not a broker saturation/throughput benchmark."""
    from sqlalchemy import func

    factory, publisher, start, emit, complete, app, settings = broker
    identifiers = [emit() for _ in range(64)]
    # Publish only this fixture's IDs, never dispatch unrelated pending work.
    with factory() as db:
        for ident in identifiers:
            publisher.publish(db.get(OutboxEvent, ident))
    with app.connection_for_write() as connection:
        queue = Queue(settings.TASK_QUEUE, channel=connection.default_channel)
        assert queue.queue_declare(passive=True).message_count == 64
    start()

    def drained():
        with factory() as db:
            return (
                db.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(
                        OutboxEvent.id.in_(identifiers),
                        OutboxEvent.status == "completed",
                    )
                )
                == 64
            )

    until(drained, timeout=40)
    with factory() as db:
        for ident in identifiers:
            publisher.publish(db.get(OutboxEvent, ident))
    # A later FIFO marker proves the duplicate burst was consumed, rather than
    # merely observing receipts left over from the original deliveries.
    marker = emit()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, marker))
    until(lambda: complete(marker), timeout=40)
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(InboxReceipt)
                .where(InboxReceipt.event_id.in_(identifiers))
            )
            == 64
        )
        assert set(
            db.scalars(
                select(OutboxEvent.handler_attempts).where(
                    OutboxEvent.id.in_(identifiers)
                )
            )
        ) == {1}


def test_killed_worker_redelivers_an_unacknowledged_inflight_job(broker):
    """Kill only the owned worker while its consumer is waiting for a DB lock."""
    from sqlalchemy import text

    factory, publisher, start, emit, complete, _app, _settings = broker
    child = start()
    ident = emit()
    with factory.begin() as blocker:
        blocker.execute(
            select(OutboxEvent).where(OutboxEvent.id == ident).with_for_update()
        ).scalar_one()
        blocker_pid = blocker.scalar(text("select pg_backend_pid()"))
        with factory() as db:
            publisher.publish(db.get(OutboxEvent, ident))

        def consumer_waiting():
            with factory() as db:
                return db.scalar(
                    text(
                        "select exists (select 1 from pg_stat_activity "
                        "where :blocker = any(pg_blocking_pids(pid)))"
                    ),
                    {"blocker": blocker_pid},
                )

        until(consumer_waiting)
        child.kill()
        child.wait(timeout=5)
        assert blocker.get(InboxReceipt, ident) is None
    start()
    until(lambda: complete(ident))
    with factory() as db:
        assert db.get(InboxReceipt, ident) is not None
        assert db.get(OutboxEvent, ident).handler_attempts == 1


def test_blocked_notification_worker_does_not_block_critical_queue(broker):
    from sqlalchemy import text

    from api.infrastructure.jobs.topology import queue_names

    factory, publisher, start, emit, complete, app, settings = broker
    names = queue_names(settings)
    start([names["notifications"]])
    slow = emit("notifications.email", {"delivery_id": uuid4()})
    with factory.begin() as blocker:
        blocker.execute(
            select(OutboxEvent).where(OutboxEvent.id == slow).with_for_update()
        ).scalar_one()
        holder = blocker.scalar(text("select pg_backend_pid()"))
        with factory() as db:
            publisher.publish(db.get(OutboxEvent, slow))

        def blocked():
            with factory() as db:
                return db.scalar(
                    text(
                        "select exists (select 1 from pg_stat_activity where :holder=any(pg_blocking_pids(pid)))"
                    ),
                    {"holder": holder},
                )

        until(blocked)
        start([names["critical"]])
        fast = emit()
        with factory() as db:
            publisher.publish(db.get(OutboxEvent, fast))
        until(lambda: complete(fast))
        assert blocked(), (
            "Slow worker must still be blocked when critical work completes"
        )
        assert not complete(slow)
        with factory() as db:
            assert db.get(InboxReceipt, fast) is not None
            assert db.get(OutboxEvent, fast).handler_attempts == 1
    until(lambda: complete(slow))


@pytest.mark.parametrize(
    "event_type,lane",
    [
        ("system.health", "critical"),
        ("dialogue.respond", "dialogue"),
        ("notifications.email", "notifications"),
        ("catalog.project", "search"),
    ],
)
def test_confirmed_publisher_routes_id_only_tasks_to_each_real_lane(
    broker, event_type, lane
):
    from api.infrastructure.jobs.topology import queue_names

    factory, publisher, _start, emit, _complete, app, settings = broker
    ident = emit(event_type)
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, ident))
    with app.connection_for_write() as connection:
        for candidate, name in queue_names(settings).items():
            queue = Queue(name, channel=connection.default_channel)
            assert queue.queue_declare(passive=True).message_count == (
                1 if candidate == lane else 0
            )
        queue = Queue(queue_names(settings)[lane], channel=connection.default_channel)
        message = queue.get(no_ack=False)
        assert message.headers["task"] == "martsplaza.execute"
        assert message.payload[0] == [str(ident)]
        assert message.payload[1] == {}
        message.ack()


def test_independent_publishers_keep_critical_delivery_moving_during_slow_confirm(
    broker,
):
    from threading import Event

    from api.infrastructure.jobs.publication import LanePublishers
    from api.infrastructure.jobs.topology import queue_names

    factory, publisher, start, emit, complete, _app, settings = broker
    start([queue_names(settings)["critical"]])
    slow = emit("notifications.email", {"delivery_id": uuid4()})
    first = emit()
    blocked, release = Event(), Event()

    class SlowNotificationPublisher:
        def publish(self, event):
            if event.id == slow:
                blocked.set()
                assert release.wait(10), "Owned confirm must be released by the test"
            publisher.publish(event)

    loops = LanePublishers(
        factory, SlowNotificationPublisher(), batch_size=1, poll_seconds=0.02
    ).start()
    try:
        assert blocked.wait(4)
        until(lambda: complete(first))
        second = emit()
        until(lambda: complete(second))
        assert not release.is_set()
        release.set()

        def published():
            with factory() as db:
                return db.get(OutboxEvent, slow).status == "published"

        until(published)
    finally:
        release.set()
        assert loops.close()


def test_dispatcher_process_publishes_checks_all_lane_heartbeats_and_stops_cleanly(
    broker,
):
    from pathlib import Path

    from api.infrastructure.jobs.topology import queue_names

    _factory, _publisher, start, emit, complete, _app, settings = broker
    start([queue_names(settings)["critical"]])
    ident = emit()
    code = (
        "import sys; from pathlib import Path; "
        "from api.infrastructure.jobs import pump; "
        "pump.HEARTBEAT=Path(sys.argv.pop()); pump.main()"
    )
    health_code = code.replace(
        "pump.main()", "sys.argv.append('--health'); pump.main()"
    )
    env = dict(
        os.environ, COMMERCE_RETENTION_ENABLED="false", TELEMETRY_ENABLED="false"
    )
    with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile() as log:
        heartbeat = str(Path(directory) / "heartbeat")
        child = subprocess.Popen(
            [sys.executable, "-c", code, heartbeat], env=env, stdout=log, stderr=log
        )
        try:
            until(lambda: complete(ident))
            until(lambda: Path(heartbeat).exists())
            health = subprocess.run(
                [sys.executable, "-c", health_code, heartbeat],
                env=env,
                capture_output=True,
                timeout=10,
            )
            assert health.returncode == 0
            child.terminate()
            child.wait(timeout=20)
            assert child.returncode == 0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
