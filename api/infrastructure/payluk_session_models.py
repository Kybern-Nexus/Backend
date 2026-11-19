"""One durable checkout-session submission per bound staging payment attempt."""
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukSessionDispatch(Base):
    __tablename__ = "payluk_session_dispatches"
    attempt_id = Column(UUID(as_uuid=True), ForeignKey("payluk_order_bindings.attempt_id", ondelete="RESTRICT"), primary_key=True)
    claim_id = Column(UUID(as_uuid=True), nullable=False)
    command_digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    encrypted_session = Column(Text)
    submitted_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint("state IN ('submitting','created','unknown','rejected','review')", name="ck_payluk_session_state"),
        CheckConstraint("state!='created' OR encrypted_session IS NOT NULL", name="ck_payluk_session_created"),
        CheckConstraint("expires_at>submitted_at", name="ck_payluk_session_expiry"),
        Index("ix_payluk_session_recovery", "state", "submitted_at"),
    )
