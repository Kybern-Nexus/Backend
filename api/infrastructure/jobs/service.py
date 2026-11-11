"""Atomic PostgreSQL work state; callers supply the same session as domain writes.

Handlers may make database changes only. External effects need another outbox or
provider idempotency/reconciliation, not a claim of generic exactly-once delivery.
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from time import perf_counter
from uuid import UUID, uuid4

from opentelemetry.trace import SpanKind
from sqlalchemy import select

from api.infrastructure.telemetry import (
    current_parent,
    diagnostic,
    observe,
    span,
    valid_parent,
)

from .models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
    utcnow,
)


@dataclass(frozen=True)
class ExecutionPolicy:
    max_handler_attempts: int = 5
    max_publish_attempts: int = 8
    retry_base_seconds: float = 2
    retry_max_seconds: float = 300
    redelivery_seconds: float = 60

    def __post_init__(self):
        if (
            min(
                self.max_handler_attempts,
                self.max_publish_attempts,
                self.retry_base_seconds,
                self.retry_max_seconds,
                self.redelivery_seconds,
            )
            <= 0
        ):
            raise ValueError("Execution limits must be positive")

    def backoff(self, attempts):
        return timedelta(
            seconds=min(
                self.retry_max_seconds,
                self.retry_base_seconds * 2 ** min(attempts - 1, 20),
            )
        )


def configured_policy():
    from api.v1.utils.config import settings

    return ExecutionPolicy(
        max_handler_attempts=settings.WORK_MAX_ATTEMPTS,
        max_publish_attempts=settings.OUTBOX_MAX_PUBLISH_ATTEMPTS,
        retry_base_seconds=settings.WORK_RETRY_BASE_SECONDS,
        retry_max_seconds=settings.WORK_RETRY_MAX_SECONDS,
        redelivery_seconds=settings.OUTBOX_REDELIVERY_SECONDS,
    )


class PermanentWorkError(Exception):
    pass


def envelope(event_type, refs):
    if not re.fullmatch(r"[a-z][a-z0-9_.]{1,95}", event_type):
        raise ValueError("Invalid event type")
    if len(refs) > 16 or not all(
        re.fullmatch(r"[a-z][a-z0-9_]{0,63}", k) for k in refs
    ):
        raise ValueError("Invalid event references")
    # References only: no chat bodies, private prices, credentials or bank details.
    return {k: str(UUID(str(v))) for k, v in refs.items()}


def instant(value=None):
    value = value or utcnow()
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Execution timestamps must be timezone-aware")
    return value


def enqueue(
    db, event_type, refs, *, now=None, event_id=None, policy=None, traceparent=None
):
    policy = policy or configured_policy()
    event = OutboxEvent(
        id=event_id or uuid4(),
        event_type=event_type,
        refs=envelope(event_type, refs),
        traceparent=valid_parent(traceparent) or current_parent(),
        available_at=instant(now),
        max_attempts=policy.max_handler_attempts,
    )
    db.add(event)
    return event


def schedule(db, event_type, refs, due_at):
    if due_at.tzinfo is None:
        raise ValueError("Deadline must be timezone-aware")
    deadline = PersistedDeadline(
        id=uuid4(),
        event_id=uuid4(),
        event_type=event_type,
        refs=envelope(event_type, refs),
        traceparent=current_parent(),
        due_at=due_at,
    )
    db.add(deadline)
    return deadline


def cancel_deadline(db, deadline_id):
    row = db.execute(
        select(PersistedDeadline)
        .where(PersistedDeadline.id == deadline_id)
        .with_for_update()
    ).scalar_one_or_none()
    if not row or row.status != "pending":
        return False
    row.status = "cancelled"
    return True


def promote_deadlines(factory, *, now=None, limit=100, policy=None):
    policy = policy or configured_policy()
    now = instant(now)
    with factory.begin() as db:
        rows = (
            db.execute(
                select(PersistedDeadline)
                .where(
                    PersistedDeadline.status == "pending",
                    PersistedDeadline.due_at <= now,
                )
                .order_by(PersistedDeadline.due_at, PersistedDeadline.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        for row in rows:
            enqueue(
                db,
                row.event_type,
                row.refs,
                event_id=row.event_id,
                traceparent=row.traceparent,
                now=now,
                policy=policy,
            )
            row.status = "emitted"
        return len(rows)


def dead_letter(db, event, now, policy):
    event.status = "dead"
    if event.event_type != "system.dead_letter":
        enqueue(
            db,
            "system.dead_letter",
            {"original_event_id": event.id},
            now=now,
            policy=policy,
        )


def publish_due(
    factory,
    publisher,
    *,
    now=None,
    limit=100,
    policy=None,
    lane=None,
    should_stop=None,
    on_progress=None,
):
    """Hold one row lock through bounded broker confirm, then commit its state.

    A crash/DB failure after broker acceptance leaves the row due for re-publication.
    Published rows remain eligible after a visibility timeout until their receipt lands.
    """
    from .routing import lane_condition

    selected_lane = (
        lane_condition(OutboxEvent.event_type, lane) if lane is not None else None
    )
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Use a publication batch of 1..1000")
    policy = policy or configured_policy()
    now = instant(now)
    count = 0
    for _ in range(limit):
        if should_stop and should_stop():
            break
        if on_progress:
            on_progress()
        with factory.begin() as db:
            row = db.execute(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status.in_(["pending", "published"]),
                    OutboxEvent.available_at <= now,
                    selected_lane if selected_lane is not None else True,
                )
                .order_by(OutboxEvent.available_at, OutboxEvent.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if row is None:
                break
            if row.publish_attempts >= policy.max_publish_attempts:
                row.last_error_class = "ReceiptTimeout"
                dead_letter(db, row, now, policy)
                count += 1
                continue
            row.publish_attempts += 1
            try:
                publisher.publish(row)
            except Exception as exc:
                # Never persist provider exception bodies/URLs or credentials.
                row.last_error_class = type(exc).__name__[:96]
                if row.publish_attempts >= policy.max_publish_attempts:
                    dead_letter(db, row, now, policy)
                else:
                    row.status = "pending"
                    row.available_at = now + policy.backoff(row.publish_attempts)
            else:
                row.last_error_class = None
                if row.event_type == "system.dead_letter":
                    row.status = "completed"
                    row.completed_at = now
                else:
                    row.status = "published"
                    row.available_at = now + timedelta(
                        seconds=policy.redelivery_seconds
                    )
            count += 1
    return count


def consume(factory, event_id, handlers, *, now=None, policy=None, traceparent=None):
    ident = UUID(str(event_id))
    with factory() as db:
        parent = db.execute(
            select(OutboxEvent.traceparent).where(OutboxEvent.id == ident)
        ).scalar_one_or_none()
    # A trusted broker attempt may refine parentage within the persisted trace.
    # Context never confers identity/authority, and an unrelated header is ignored.
    header = valid_parent(traceparent)
    if parent and header and header.split("-")[1] == parent.split("-")[1]:
        parent = header
    started = perf_counter()
    outcome = "failed"
    with span("work.consume", parent=parent, kind=SpanKind.CONSUMER):
        try:
            outcome = _consume(factory, ident, handlers, now=now, policy=policy)
            return outcome
        finally:
            observe("work.consume", outcome, perf_counter() - started)
            diagnostic("work.attempt", event_id=str(ident), outcome=outcome)


def _consume(factory, event_id, handlers, *, now=None, policy=None):
    policy = policy or configured_policy()
    ident = UUID(str(event_id))
    now = instant(now)
    try:
        with factory.begin() as db:
            row = db.execute(
                select(OutboxEvent).where(OutboxEvent.id == ident).with_for_update()
            ).scalar_one_or_none()
            if row is None:
                return "missing"
            if row.status in {"completed", "dead"}:
                return row.status
            if row.status == "pending" and row.available_at > now:
                return "not_due"
            if db.get(InboxReceipt, ident):
                return "completed"
            if row.schema_version != 1 or row.event_type not in handlers:
                raise PermanentWorkError("Unsupported event schema or handler")
            handlers[row.event_type](db, row)
            db.add(
                InboxReceipt(event_id=ident, handler=row.event_type, completed_at=now)
            )
            row.handler_attempts += 1
            row.status, row.completed_at = "completed", now
            row.last_error_class = None
            return "completed"
    except Exception as exc:
        # The handler transaction rolled back, including all domain writes/receipt.
        # If recording this failure also fails, propagate for broker/DLQ/recovery.
        with factory.begin() as db:
            row = db.execute(
                select(OutboxEvent).where(OutboxEvent.id == ident).with_for_update()
            ).scalar_one()
            if row.status in {"completed", "dead"}:
                return row.status
            row.handler_attempts += 1
            row.last_error_class = type(exc).__name__[:96]
            if (
                isinstance(exc, PermanentWorkError)
                or row.handler_attempts >= row.max_attempts
            ):
                dead_letter(db, row, now, policy)
            else:
                row.status = "pending"
                row.available_at = now + policy.backoff(row.handler_attempts)
            return row.status


def replay(db, event_id, *, actor_id, reason_code, now=None):
    actor_id = UUID(str(actor_id))
    if not re.fullmatch(r"[a-z][a-z0-9_.]{1,95}", reason_code):
        raise ValueError("A structured replay reason code is required")
    row = db.execute(
        select(OutboxEvent).where(OutboxEvent.id == event_id).with_for_update()
    ).scalar_one()
    if row.status != "dead" or db.get(InboxReceipt, row.id):
        raise ValueError("Only failed, uncompleted events may be replayed")
    db.add(
        WorkReplayAudit(
            event_id=row.id,
            actor_id=actor_id,
            reason_code=reason_code,
            previous_handler_attempts=row.handler_attempts,
            previous_publish_attempts=row.publish_attempts,
        )
    )
    row.status, row.available_at = "pending", instant(now)
    row.publish_attempts, row.handler_attempts, row.last_error_class = 0, 0, None
