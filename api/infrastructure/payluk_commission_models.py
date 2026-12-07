"""Immutable canonical merchant-commission observations; no payout authority."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukCommissionObservation(Base):
    __tablename__ = "payluk_commission_observations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_order_bindings.attempt_id"),
        nullable=False,
    )
    collection_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_commission_collections.id")
    )
    merchant_id = Column(BigInteger, nullable=False)
    provider_id = Column(String(24), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    canonical_digest = Column(String(64), nullable=False)
    encrypted_record = Column(Text, nullable=False)
    state = Column(String(16), nullable=False)
    reason = Column(String(60))
    observed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "merchant_id",
            "provider_id",
            "canonical_digest",
            name="uq_payluk_commission_observation",
        ),
        CheckConstraint(
            "merchant_id>0 AND ((state='recorded' AND collection_id IS NOT NULL AND reason IS NULL) OR (state='waiver_due' AND collection_id IS NULL AND reason IS NULL) OR (state='review' AND collection_id IS NULL AND reason IS NOT NULL))",
            name="ck_payluk_commission_observation",
        ),
        Index("ix_payluk_commission_attempt", "attempt_id", "observed_at"),
    )


class PaylukCommissionPoll(Base):
    __tablename__ = "payluk_commission_polls"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_order_bindings.attempt_id"),
        nullable=False,
    )
    source_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_commission_observations.id"),
        nullable=False,
    )
    merchant_id = Column(BigInteger, nullable=False)
    provider_id = Column(String(24), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    context_digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    next_at = Column(DateTime(timezone=True), nullable=False)
    fresh_until = Column(DateTime(timezone=True), nullable=False)
    monitor_until = Column(DateTime(timezone=True), nullable=False)
    checked_at = Column(DateTime(timezone=True))
    observed_at = Column(DateTime(timezone=True))
    record_digest = Column(String(64))
    encrypted_record = Column(Text)
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    event_id = Column(UUID(as_uuid=True), ForeignKey("outbox_events.id"))
    reason = Column(String(60))
    __table_args__ = (
        UniqueConstraint(
            "merchant_id", "provider_id", name="uq_payluk_commission_poll"
        ),
        CheckConstraint(
            "merchant_id>0 AND attempts>=0 AND state IN ('ready','reading','review')",
            name="ck_payluk_commission_poll",
        ),
        Index("ix_payluk_commission_poll_due", "state", "next_at"),
        Index("ix_payluk_commission_poll_attempt", "attempt_id"),
    )
