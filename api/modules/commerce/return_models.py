"""Immutable private return arrangements and physical receipt audit."""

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


class ReturnEvent(Base):
    __tablename__ = "commerce_return_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    sequence = Column(Integer, nullable=False)
    kind = Column(String(24), nullable=False)
    target_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_return_events.id", ondelete="CASCADE")
    )
    data = Column(JSONB, nullable=False)
    ciphertext = Column(Text)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    due_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_return_command"),
        UniqueConstraint("case_id", "sequence", name="uq_return_sequence"),
        CheckConstraint(
            "sequence>0 AND kind IN ('proposed','accepted','delivery_verified','seller_confirmed','seller_problem','window_elapsed')",
            name="ck_return_kind",
        ),
    )
