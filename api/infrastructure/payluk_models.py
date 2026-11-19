"""Private staging integration provenance; never browser response schemas."""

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

from api.infrastructure.jobs.models import utcnow
from api.v1.database.db import Base


class PaylukCustomerBinding(Base):
    __tablename__ = "payluk_customer_bindings"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    environment = Column(String(8), nullable=False, default="test")
    merchant_id = Column(BigInteger, nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    profile_digest = Column(String(64), nullable=False)
    encrypted_profile = Column(Text, nullable=False)
    consent_version = Column(String(96), nullable=False)
    consent_at = Column(DateTime(timezone=True), nullable=False)
    customer_id = Column(String(24))
    state = Column(String(16), nullable=False, default="claimed")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    verified_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("environment", "merchant_id", "user_id", name="uq_payluk_binding_owner"),
        UniqueConstraint("environment", "merchant_id", "customer_id", name="uq_payluk_binding_customer"),
        CheckConstraint("environment IN ('test','live') AND merchant_id>0", name="ck_payluk_binding_scope"),
        CheckConstraint("state IN ('claimed','verified','review')", name="ck_payluk_binding_state"),
        CheckConstraint("state!='verified' OR (customer_id IS NOT NULL AND verified_at IS NOT NULL)", name="ck_payluk_binding_verified"),
    )


class PaylukWebhookIntake(Base):
    __tablename__ = "payluk_webhook_intake"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    environment = Column(String(8), nullable=False, default="test")
    merchant_id = Column(BigInteger, nullable=False)
    event = Column(String(100), nullable=False)
    semantic_key = Column(String(64), nullable=False)
    payload_digest = Column(String(64), nullable=False)
    encrypted_payload = Column(Text, nullable=False)
    state = Column(String(16), nullable=False)
    duplicates = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("environment", "merchant_id", "semantic_key", "payload_digest", name="uq_payluk_intake_delivery"),
        Index("ix_payluk_intake_pending", "state", "created_at", "id"),
        Index("ix_payluk_intake_semantic", "environment", "merchant_id", "semantic_key"),
        CheckConstraint("environment IN ('test','live') AND merchant_id>0", name="ck_payluk_intake_scope"),
        CheckConstraint("state IN ('pending','ignored','review','verified')", name="ck_payluk_intake_state"),
        CheckConstraint("duplicates>=0", name="ck_payluk_intake_duplicates"),
    )
