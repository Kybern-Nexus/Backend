"""Immutable human decisions and review audit; never provider settlement facts."""

from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class DisputeHumanEvent(Base):
    __tablename__ = "commerce_dispute_human_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    staff_actor_id = Column(UUID(as_uuid=True), ForeignKey("admin_users.id"))
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    sequence = Column(Integer, nullable=False)
    kind = Column(String(24), nullable=False)
    target_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_human_events.id", ondelete="CASCADE"),
    )
    data = Column(JSONB, nullable=False)
    reason_ciphertext = Column(Text)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    review_until = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_human_case_command"),
        UniqueConstraint("case_id", "sequence", name="uq_human_case_sequence"),
        CheckConstraint(
            "sequence>0 AND kind IN ('decision','review_requested','review_accepted','review_rejected','window_elapsed')",
            name="ck_human_event_kind",
        ),
    )
