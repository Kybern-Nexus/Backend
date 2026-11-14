"""Leased read-only reconciliation and a distributed staging API call budget."""

from uuid import uuid4
from sqlalchemy import Column, String, Text, DateTime, Integer, BigInteger, ForeignKey, CheckConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base
from api.infrastructure.jobs.models import utcnow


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
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint("state IN ('queued','running','retry','verified','review','dead')", name="ck_payluk_verification_state"),
        CheckConstraint("attempts>=0", name="ck_payluk_verification_attempts"),
        Index("ix_payluk_verification_state", "state", "updated_at"),
    )


class PaylukAPIBudget(Base):
    __tablename__ = "payluk_api_budgets"
    merchant_id = Column(BigInteger, primary_key=True)
    next_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("merchant_id>0", name="ck_payluk_budget_scope"),)
