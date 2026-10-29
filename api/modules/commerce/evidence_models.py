"""Bounded private case photos, encrypted and committed with their audit entry."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    ForeignKey,
    String,
    Text,
    Integer,
    DateTime,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class DisputeEvidence(Base):
    __tablename__ = "commerce_dispute_evidence"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entry_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_entries.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    byte_length = Column(Integer, nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    ciphertext = Column(Text, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "byte_length>0 AND byte_length<=524288 AND width>0 AND width<=1600 AND height>0 AND height<=1600",
            name="ck_evidence_photo_bounds",
        ),
    )
