"""Real PostgreSQL transactions and concurrent sessions; no external providers."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs.models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
)
from api.infrastructure.jobs.service import (
    ExecutionPolicy,
    cancel_deadline,
    consume,
    enqueue,
    promote_deadlines,
    publish_due,
    replay,
    schedule,
)
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.database.db import engine
from main import app  # noqa: F401 - register existing domain model relationships

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolate_retained_work():
    """Retain other scenarios unchanged while exercising global SKIP LOCKED scans."""
    assert engine.url.database == "backend_verify"
    factory = sessionmaker(bind=engine)
    with factory() as guard:
        guard.execute(
            select(OutboxEvent.id)
            .where(OutboxEvent.status.in_(["pending", "published"]))
            .with_for_update(skip_locked=True)
        ).all()
        guard.execute(
            select(PersistedDeadline.id)
            .where(PersistedDeadline.status == "pending")
            .with_for_update(skip_locked=True)
        ).all()
        try:
            yield
        finally:
            guard.rollback()


@pytest.fixture
def work():
    assert engine.url.database == "backend_verify"
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    actor, ids, deadlines = uuid4(), set(), set()
    with factory.begin() as db:
        db.add(
            User(
                id=actor,
                first_name="0",
                last_name="Synthetic",
                email=f"{actor}@example.test",
                role=RoleType.BUYER,
            )
        )
    try:
        yield factory, actor, ids, deadlines
    finally:
        with factory.begin() as db:
            for child in db.execute(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "system.dead_letter"
                )
            ).scalars():
                if child.refs.get("original_event_id") in {str(x) for x in ids}:
                    ids.add(child.id)
            db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(ids)))
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
            db.execute(
                delete(PersistedDeadline).where(PersistedDeadline.id.in_(deadlines))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))
            from api.modules.admin.models import AdminUser

            db.execute(delete(AdminUser).where(AdminUser.marketplace_user_id == actor))
            db.execute(delete(User).where(User.id == actor))


def emit(work, now, policy=ExecutionPolicy(), event_type="test.increment"):
    factory, actor, ids, _ = work
    ident = uuid4()
    ids.add(ident)
    with factory.begin() as db:
        enqueue(
            db, event_type, {"user_id": actor}, now=now, event_id=ident, policy=policy
        )
    return ident


def increment(db, event):
    user = db.get(User, event.refs["user_id"])
    user.first_name = str(int(user.first_name) + 1)


def value(work):
    with work[0]() as db:
        return db.get(User, work[1]).first_name


class Publisher:
    def __init__(self, fail=False):
        self.ids, self.fail = [], fail

    def publish(self, event):
        self.ids.append(event.id)
        if self.fail:
            raise OSError("private-provider-details-must-not-be-stored")


def test_domain_and_outbox_rollback_together(work, controlled_clock):
    factory, actor, ids, _ = work
    ident = uuid4()
    ids.add(ident)
    with pytest.raises(RuntimeError):
        with factory.begin() as db:
            db.get(User, actor).first_name = "changed"
            enqueue(
                db,
                "test.increment",
                {"user_id": actor},
                event_id=ident,
                now=controlled_clock.now(),
            )
            raise RuntimeError("rollback")
    assert value(work) == "0"
    with factory() as db:
        assert db.get(OutboxEvent, ident) is None


def test_duplicate_delivery_has_one_domain_effect(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    for _ in range(2):
        assert (
            consume(
                work[0],
                ident,
                {"test.increment": increment},
                now=controlled_clock.now(),
            )
            == "completed"
        )
    assert value(work) == "1"
    with work[0]() as db:
        assert db.get(InboxReceipt, ident) is not None


def test_handler_failure_rolls_back_effect_and_defers_retry(work, controlled_clock):
    ident = emit(work, controlled_clock.now())

    def broken(db, event):
        increment(db, event)
        raise RuntimeError("private failure detail")

    assert (
        consume(work[0], ident, {"test.increment": broken}, now=controlled_clock.now())
        == "pending"
    )
    assert value(work) == "0"
    assert (
        consume(
            work[0], ident, {"test.increment": increment}, now=controlled_clock.now()
        )
        == "not_due"
    )
    controlled_clock.advance(seconds=2)
    assert (
        consume(
            work[0], ident, {"test.increment": increment}, now=controlled_clock.now()
        )
        == "completed"
    )
    assert value(work) == "1"
    with work[0]() as db:
        assert db.get(OutboxEvent, ident).handler_attempts == 2


def test_exhaustion_dead_letter_and_audited_replay(work, controlled_clock):
    ident = emit(work, controlled_clock.now(), ExecutionPolicy(max_handler_attempts=2))

    def broken(db, event):
        raise RuntimeError("SECRET FAILURE BODY")

    assert (
        consume(work[0], ident, {"test.increment": broken}, now=controlled_clock.now())
        == "pending"
    )
    controlled_clock.advance(seconds=2)
    assert (
        consume(work[0], ident, {"test.increment": broken}, now=controlled_clock.now())
        == "dead"
    )
    with work[0].begin() as db:
        event = db.get(OutboxEvent, ident)
        assert event.last_error_class == "RuntimeError"
        assert db.execute(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "system.dead_letter",
                OutboxEvent.refs["original_event_id"].astext == str(ident),
            )
        ).scalar_one().refs == {"original_event_id": str(ident)}
        replay(
            db,
            ident,
            actor_id=work[1],
            reason_code="operator.retry",
            now=controlled_clock.now(),
        )
    assert (
        consume(
            work[0], ident, {"test.increment": increment}, now=controlled_clock.now()
        )
        == "completed"
    )
    with work[0].begin() as db:
        audit = db.execute(
            select(WorkReplayAudit).where(WorkReplayAudit.event_id == ident)
        ).scalar_one()
        assert audit.previous_handler_attempts == 2 and audit.actor_id == work[1]
        with pytest.raises(ValueError):
            replay(db, ident, actor_id=work[1], reason_code="operator.retry")


def test_unknown_handler_is_quarantined(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    assert consume(work[0], ident, {}, now=controlled_clock.now()) == "dead"
    assert value(work) == "0"


def test_confirm_uncertainty_and_missing_receipt_recover(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    publisher = Publisher(fail=True)
    publish_due(work[0], publisher, now=controlled_clock.now(), limit=1)
    with work[0]() as db:
        assert db.get(OutboxEvent, ident).status == "pending"
    controlled_clock.advance(seconds=2)
    publisher.fail = False
    publish_due(work[0], publisher, now=controlled_clock.now(), limit=1)
    controlled_clock.advance(seconds=61)
    publish_due(work[0], publisher, now=controlled_clock.now(), limit=1)
    assert publisher.ids == [ident, ident, ident]
    assert (
        consume(
            work[0], ident, {"test.increment": increment}, now=controlled_clock.now()
        )
        == "completed"
    )
    assert (
        consume(
            work[0], ident, {"test.increment": increment}, now=controlled_clock.now()
        )
        == "completed"
    )
    assert value(work) == "1"


def test_publish_failures_are_bounded(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    policy = ExecutionPolicy(max_publish_attempts=2)
    publisher = Publisher(fail=True)
    publish_due(work[0], publisher, now=controlled_clock.now(), limit=1, policy=policy)
    controlled_clock.advance(seconds=2)
    publish_due(work[0], publisher, now=controlled_clock.now(), limit=1, policy=policy)
    with work[0]() as db:
        row = db.get(OutboxEvent, ident)
        assert (
            row.status == "dead"
            and row.publish_attempts == 2
            and row.last_error_class == "OSError"
        )


def test_locked_events_do_not_block_other_dispatchers(work, controlled_clock):
    first = emit(work, controlled_clock.now())
    controlled_clock.advance(seconds=1)
    second = emit(work, controlled_clock.now())
    publisher = Publisher()
    with work[0].begin() as db:
        db.execute(
            select(OutboxEvent).where(OutboxEvent.id == first).with_for_update()
        ).scalar_one()
        assert publish_due(work[0], publisher, now=controlled_clock.now(), limit=1) == 1
        assert publisher.ids == [second]


def test_competing_deliveries_share_receipt_lock(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(
            pool.map(
                lambda _: consume(
                    work[0],
                    ident,
                    {"test.increment": increment},
                    now=controlled_clock.now(),
                ),
                range(2),
            )
        )
    assert outcomes == ["completed", "completed"] and value(work) == "1"


def test_deadline_recovery_and_cancellation_survive_new_sessions(
    work, controlled_clock
):
    factory, actor, ids, deadlines = work
    with factory.begin() as db:
        due = schedule(
            db,
            "test.increment",
            {"user_id": actor},
            controlled_clock.now() + timedelta(hours=1),
        )
        cancelled = schedule(
            db, "test.increment", {"user_id": actor}, controlled_clock.now()
        )
        db.flush()
        ids.update([due.event_id, cancelled.event_id])
        deadlines.update([due.id, cancelled.id])
        cancel_deadline(db, cancelled.id)
    controlled_clock.advance(seconds=4 * 3600)
    restarted = sessionmaker(bind=engine)
    assert promote_deadlines(restarted, now=controlled_clock.now()) == 1
    assert promote_deadlines(restarted, now=controlled_clock.now()) == 0
    assert (
        consume(
            restarted,
            due.event_id,
            {"test.increment": increment},
            now=controlled_clock.now(),
        )
        == "completed"
    )
    assert value(work) == "1"


def test_deadline_promotion_rolls_back_atomically(work, controlled_clock, monkeypatch):
    from api.infrastructure.jobs import service

    factory, actor, ids, deadlines = work
    with factory.begin() as db:
        row = schedule(db, "test.increment", {"user_id": actor}, controlled_clock.now())
        db.flush()
        ident = row.id
        ids.add(row.event_id)
        deadlines.add(ident)
    original = service.enqueue

    def broken(*args, **kwargs):
        raise RuntimeError("forced precommit crash")

    monkeypatch.setattr(service, "enqueue", broken)
    with pytest.raises(RuntimeError):
        promote_deadlines(factory, now=controlled_clock.now())
    with factory() as db:
        assert db.get(PersistedDeadline, ident).status == "pending"
    monkeypatch.setattr(service, "enqueue", original)
    assert promote_deadlines(factory, now=controlled_clock.now()) == 1


def test_successful_redispatch_without_receipt_is_bounded(work, controlled_clock):
    ident = emit(work, controlled_clock.now())
    publisher = Publisher()
    policy = ExecutionPolicy(max_publish_attempts=2, redelivery_seconds=5)
    for _ in range(3):
        publish_due(
            work[0], publisher, now=controlled_clock.now(), limit=1, policy=policy
        )
        controlled_clock.advance(seconds=6)
    assert publisher.ids == [ident, ident]
    with work[0]() as db:
        row = db.get(OutboxEvent, ident)
        assert row.status == "dead" and row.last_error_class == "ReceiptTimeout"


def test_trace_context_is_durable_and_private_baggage_is_excluded(work, monkeypatch):
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from api.infrastructure import telemetry
    from verification.test_telemetry import config

    spans = InMemorySpanExporter()
    runtime = telemetry.Runtime(
        config(),
        span_exporter=spans,
        log_exporter=InMemoryLogRecordExporter(),
        metric_reader=InMemoryMetricReader(),
    )
    monkeypatch.setattr(telemetry, "_runtime", runtime)
    factory, actor, ids, _ = work
    ident = uuid4()
    ids.add(ident)
    try:
        with telemetry.span("http.request"):
            expected = telemetry.current_parent()
            with factory.begin() as db:
                enqueue(db, "test.increment", {"user_id": actor}, event_id=ident)
        with factory() as db:
            row = db.get(OutboxEvent, ident)
            assert row.traceparent == expected
            assert set(row.refs) == {"user_id"}
        assert consume(factory, ident, {"test.increment": increment}) == "completed"
        runtime.traces.force_flush()
        finished = spans.get_finished_spans()
        assert {s.name for s in finished} == {"http.request", "work.consume"}
        assert len({s.context.trace_id for s in finished}) == 1
        assert value(work) == "1"
    finally:
        runtime.shutdown()


def test_failed_export_preserves_committed_work_and_replay_audit(work, monkeypatch):
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

    from api.infrastructure import telemetry
    from verification.test_telemetry import config

    class Offline(SpanExporter):
        attempts = 0

        def export(self, spans):
            self.attempts += 1
            return SpanExportResult.FAILURE

    exporter = Offline()
    runtime = telemetry.Runtime(
        config(),
        span_exporter=exporter,
        log_exporter=InMemoryLogRecordExporter(),
        metric_reader=InMemoryMetricReader(),
    )
    monkeypatch.setattr(telemetry, "_runtime", runtime)
    factory, actor, ids, _ = work
    ident = uuid4()
    ids.add(ident)
    try:
        with telemetry.span("http.request"):
            with factory.begin() as db:
                enqueue(db, "test.increment", {"user_id": actor}, event_id=ident)
        # Missing handler is quarantined; audited replay remains durable while export fails.
        assert consume(factory, ident, {}) == "dead"
        with factory.begin() as db:
            replay(db, ident, actor_id=actor, reason_code="test.recover")
        assert consume(factory, ident, {"test.increment": increment}) == "completed"
        runtime.traces.force_flush()
        assert exporter.attempts > 0
        with factory() as db:
            assert db.get(InboxReceipt, ident)
            assert (
                len(
                    db.execute(
                        select(WorkReplayAudit).where(WorkReplayAudit.event_id == ident)
                    )
                    .scalars()
                    .all()
                )
                == 1
            )
        assert value(work) == "1"
    finally:
        runtime.shutdown()
