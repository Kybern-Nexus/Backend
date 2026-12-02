"""Original-seller refund supplements; immutable commands, consent and receipts."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.infrastructure.jobs.models import utcnow
from api.v1.database.db import Base


class RefundFunding(Base):
    __tablename__ = "buyer_refund_funding"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    reference = Column(String(40), nullable=False, unique=True)
    refund_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_wallet_refunds.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    seller_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    buyer_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    source_version = Column(String(64), nullable=False)
    funding_kind = Column(
        String(24),
        nullable=False,
        default="original_fee",
        server_default="original_fee",
    )
    release_fingerprint = Column(String(64))
    seller_customer_id = Column(String(24), nullable=False)
    buyer_customer_id = Column(String(24), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    fee_minor = Column(BigInteger)
    state = Column(String(24), nullable=False, default="queued")
    phase = Column(String(24), nullable=False, default="recipient")
    reason = Column(String(64))
    context = Column(Text)
    quote_version = Column(String(64))
    confirmed_at = Column(DateTime(timezone=True))
    submitted_at = Column(DateTime(timezone=True))
    credited_at = Column(DateTime(timezone=True))
    reconciliation_required_at = Column(DateTime(timezone=True))
    sender_operation_id = Column(String(24))
    buyer_operation_id = Column(String(24))
    allocations = Column(JSONB, nullable=False, default=list)
    sender_record = Column(Text)
    buyer_record = Column(Text)
    journal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_journals.id", ondelete="RESTRICT"),
    )
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    attempts = Column(Integer, nullable=False, default=0)
    next_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint(
            "funding_kind='original_fee' AND release_fingerprint IS NULL OR funding_kind='post_release' AND release_fingerprint IS NOT NULL AND length(release_fingerprint)=64",
            name="ck_refund_funding_kind",
        ),
        UniqueConstraint("seller_id", "client_id", name="uq_refund_funding_command"),
        UniqueConstraint(
            "credential_scope", "sender_operation_id", name="uq_refund_funding_sender"
        ),
        UniqueConstraint(
            "credential_scope", "buyer_operation_id", name="uq_refund_funding_buyer"
        ),
        Index(
            "uq_refund_funding_active",
            "refund_id",
            unique=True,
            postgresql_where=text("state NOT IN ('failed','expired')"),
        ),
        Index("ix_refund_funding_due", "state", "next_at"),
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991 AND (fee_minor IS NULL OR (fee_minor>=0 AND amount_minor::numeric+fee_minor<=9007199254740991)) AND seller_id<>buyer_id AND seller_customer_id<>buyer_customer_id",
            name="ck_refund_funding_amount",
        ),
        CheckConstraint(
            "state IN ('queued','quote_unknown','quoted','confirmed','submitting','unknown','credited','failed','expired','review') AND phase IN ('recipient','phone','quote','quote_read','recheck','recheck_phone','intent','execute','sender','buyer')",
            name="ck_refund_funding_state",
        ),
        CheckConstraint(
            "state NOT IN ('confirmed','submitting','unknown','credited') OR (confirmed_at IS NOT NULL AND quote_version IS NOT NULL AND fee_minor IS NOT NULL AND jsonb_array_length(allocations)>0)",
            name="ck_refund_funding_consent",
        ),
        CheckConstraint(
            "state<>'credited' OR (submitted_at IS NOT NULL AND credited_at IS NOT NULL AND sender_record IS NOT NULL AND buyer_record IS NOT NULL AND sender_operation_id IS NOT NULL AND buyer_operation_id IS NOT NULL AND journal_id IS NOT NULL)",
            name="ck_refund_funding_credit",
        ),
    )


class FundingObservation(Base):
    __tablename__ = "buyer_refund_funding_observations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    funding_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_refund_funding.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    phase = Column(String(24), nullable=False)
    digest = Column(String(64), nullable=False)
    ciphertext = Column(Text, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
