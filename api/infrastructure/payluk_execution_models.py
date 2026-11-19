"""Leased read-only reconciliation and a distributed staging API call budget."""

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
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from api.infrastructure.jobs.models import utcnow
from api.v1.database.db import Base


class PaylukVerification(Base):
    __tablename__ = "payluk_verifications"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    intake_id = Column(UUID(as_uuid=True), ForeignKey("payluk_webhook_intake.id", ondelete="RESTRICT"), nullable=False, unique=True)
    state = Column(String(16), nullable=False, default="queued")
    attempts = Column(Integer, nullable=False, default=0)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    recovery_id = Column(UUID(as_uuid=True), ForeignKey("persisted_deadlines.id", ondelete="RESTRICT"))
    encrypted_canonical = Column(Text)
    canonical_digest = Column(String(64))
    reason = Column(String(40))
    settlement_projection_version = Column(Integer)
    settlement_escrow_id = Column(String(24))
    settlement_reference = Column(String(100))
    canonical_resource_id = Column(String(24))
    settlement_adverse = Column(Integer)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint("state IN ('queued','running','retry','verified','review','dead')", name="ck_payluk_verification_state"),
        CheckConstraint("attempts>=0", name="ck_payluk_verification_attempts"),
        Index("ix_payluk_verification_state", "state", "updated_at"),
        CheckConstraint("settlement_projection_version IS NULL OR (settlement_projection_version=1 AND settlement_adverse IN (0,1) AND settlement_adverse IS NOT NULL)", name="ck_payluk_settlement_projection"),
        Index("ix_payluk_settlement_unprojected", "intake_id", postgresql_where=text("state='verified' AND settlement_projection_version IS NULL")),
        Index("ix_payluk_settlement_escrow", "settlement_escrow_id", "settlement_adverse"),
        Index("ix_payluk_settlement_reference", "settlement_reference", "settlement_adverse"),
        Index("ix_payluk_canonical_resource", "canonical_resource_id", "state"),
    )


class PaylukAPIBudget(Base):
    __tablename__ = "payluk_api_budgets"
    merchant_id = Column(BigInteger, primary_key=True)
    next_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("merchant_id>0", name="ck_payluk_budget_scope"),)
