from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base

from .routing import LANES, lane_condition


def utcnow():
    return datetime.now(timezone.utc)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_type = Column(String(96), nullable=False)
    schema_version = Column(Integer, nullable=False, default=1, server_default="1")
    refs = Column(JSONB, nullable=False)
    traceparent = Column(String(55))
    status = Column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    available_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
    completed_at = Column(DateTime(timezone=True))
    publish_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    handler_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    max_attempts = Column(Integer, nullable=False, default=5, server_default="5")
    last_error_class = Column(String(96))
    __table_args__ = (
        Index("ix_outbox_due", "status", "available_at"),
        CheckConstraint(
            "status IN ('pending','published','completed','dead')",
            name="ck_outbox_state",
        ),
        CheckConstraint(
            "publish_attempts >= 0 AND handler_attempts >= 0 AND max_attempts > 0",
            name="ck_outbox_attempts",
        ),
    )


# Selection uses a fixed lane predicate and oldest available/id order. Keep
# metadata in sync with the frozen Alembic index revision and routing tests.
for _lane in LANES:
    Index(
        "ix_outbox_lane_" + _lane,
        OutboxEvent.available_at,
        OutboxEvent.id,
        postgresql_where=OutboxEvent.status.in_(["pending", "published"])
        & lane_condition(OutboxEvent.event_type, _lane),
    )


class InboxReceipt(Base):
    __tablename__ = "inbox_receipts"
    event_id = Column(
        UUID(as_uuid=True), ForeignKey("outbox_events.id"), primary_key=True
    )
    handler = Column(String(96), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class WorkReplayAudit(Base):
    __tablename__ = "work_replay_audit"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id = Column(
        UUID(as_uuid=True), ForeignKey("outbox_events.id"), nullable=False, index=True
    )
    actor_id = Column(UUID(as_uuid=True), nullable=False)
    reason_code = Column(String(96), nullable=False)
    previous_handler_attempts = Column(Integer, nullable=False)
    previous_publish_attempts = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class PersistedDeadline(Base):
    __tablename__ = "persisted_deadlines"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id = Column(UUID(as_uuid=True), nullable=False, unique=True, default=uuid4)
    event_type = Column(String(96), nullable=False)
    refs = Column(JSONB, nullable=False)
    traceparent = Column(String(55))
    due_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
    __table_args__ = (
        Index("ix_deadlines_due", "status", "due_at"),
        CheckConstraint(
            "status IN ('pending','emitted','cancelled')", name="ck_deadline_state"
        ),
    )
