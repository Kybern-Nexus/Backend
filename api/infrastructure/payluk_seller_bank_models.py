"""Private merchant bank setup, distinct from buyer refund-bank records."""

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
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.infrastructure.jobs.models import utcnow
from api.v1.database.db import Base


class PaylukBankDirectory(Base):
    __tablename__ = "payluk_bank_directory"
    credential_scope = Column(String(64), primary_key=True)
    entries = Column(JSONB, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class PaylukSellerBank(Base):
    __tablename__ = "payluk_seller_banks"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    binding_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    merchant_id = Column(BigInteger, nullable=False)
    credential_scope = Column(String(64), nullable=False)
    profile_digest = Column(String(64), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    owner_type = Column(String(16), nullable=False)
    notice_version = Column(String(96), nullable=False)
    ciphertext = Column(Text, nullable=False)
    state = Column(String(16), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    reason = Column(String(40))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    confirmed_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("store_id", "client_id", name="uq_seller_bank_command"),
        CheckConstraint(
            "merchant_id>0 AND attempts BETWEEN 0 AND 3 AND owner_type IN ('individual','business') AND state IN ('resolving','resolved','confirmed','review') AND (state!='confirmed' OR confirmed_at IS NOT NULL)",
            name="ck_seller_bank_state",
        ),
        Index("ix_seller_bank_latest", "store_id", "user_id", "created_at", "id"),
    )


class PaylukSellerBankAudit(Base):
    __tablename__ = "payluk_seller_bank_audit"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    bank_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_seller_banks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    actor_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    kind = Column(String(24), nullable=False)
    reason = Column(String(40))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint(
            "kind IN ('requested','resolved','confirmed','unavailable','review')",
            name="ck_seller_bank_audit_kind",
        ),
    )


class PaylukSellerProfileConsent(Base):
    __tablename__ = "payluk_seller_profile_consents"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    version = Column(String(96), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("store_id", "client_id", name="uq_seller_profile_consent"),
    )
