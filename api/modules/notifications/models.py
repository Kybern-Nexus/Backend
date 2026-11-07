from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class EmailDelivery(Base):
    __tablename__ = "notification_email_deliveries"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id = Column(
        UUID(as_uuid=True),
        ForeignKey("outbox_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    state = Column(String(16), nullable=False, default="queued")
    attempts = Column(Integer, nullable=False, default=0)
    available_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    recovery_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued','running','accepted','failed','uncertain','suppressed')",
            name="ck_notification_email_state",
        ),
        CheckConstraint("attempts >= 0", name="ck_notification_email_attempts"),
        Index("ix_notification_email_state", "state", "available_at"),
    )


class PushDelivery(Base):
    __tablename__ = "notification_push_deliveries"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id = Column(
        UUID(as_uuid=True),
        ForeignKey("outbox_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    subscription_id = Column(
        UUID(as_uuid=True),
        ForeignKey("notification_push_subscriptions.id", ondelete="SET NULL"),
    )
    state = Column(String(16), nullable=False, default="queued")
    attempts = Column(Integer, nullable=False, default=0)
    available_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    recovery_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued','running','accepted','failed','uncertain','suppressed')",
            name="ck_notification_push_state",
        ),
        CheckConstraint("attempts >= 0", name="ck_notification_push_attempts"),
        Index("ix_notification_push_state", "state", "available_at"),
    )


class RecoveryAudit(Base):
    __tablename__ = "notification_recovery_audit"
    command_id = Column(UUID(as_uuid=True), primary_key=True)
    channel = Column(String(8), nullable=False)
    delivery_id = Column(UUID(as_uuid=True), nullable=False)
    action = Column(String(24), nullable=False)
    operator_ref = Column(String(160), nullable=False)
    reason_code = Column(String(48), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    previous_state = Column(String(16), nullable=False)
    previous_attempts = Column(Integer, nullable=False)
    previous_updated_at = Column(DateTime(timezone=True), nullable=False)
    result_state = Column(String(16), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "channel IN ('email','push')", name="ck_notification_recovery_channel"
        ),
        CheckConstraint(
            "action IN ('retry_failed','suppress_uncertain')",
            name="ck_notification_recovery_action",
        ),
        Index("ix_notification_recovery_delivery", "channel", "delivery_id"),
    )
