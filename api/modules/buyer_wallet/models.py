"""Durable provider provenance, local reservations and no invented cash."""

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


class WalletRefund(Base):
    __tablename__ = "buyer_wallet_refunds"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    reference = Column(String(32), nullable=False, unique=True)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_order_bindings.attempt_id", ondelete="RESTRICT"),
        nullable=False,
    )
    buyer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_kind = Column(String(24), nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    source_version = Column(String(64), nullable=False)
    plan = Column(JSONB, nullable=False)
    expected_minor = Column(BigInteger, nullable=False)
    credited_minor = Column(BigInteger, nullable=False, default=0)
    state = Column(String(24), nullable=False, default="queued")
    phase = Column(String(24), nullable=False, default="inspect")
    reason = Column(String(64))
    credential_scope = Column(String(64), nullable=False)
    context_digest = Column(String(64), nullable=False)
    credit_page = Column(Integer, nullable=False, default=1)
    history_total = Column(Integer)
    candidate_reference = Column(String(100))
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    attempts = Column(Integer, nullable=False, default=0)
    event_id = Column(
        UUID(as_uuid=True), ForeignKey("outbox_events.id", ondelete="RESTRICT")
    )
    next_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("source_kind", "source_id", name="uq_wallet_refund_source"),
        CheckConstraint(
            "expected_minor>0 AND credited_minor>=0 AND credited_minor<=expected_minor AND credit_page BETWEEN 1 AND 100 AND state IN ('queued','reading','submitting','unknown','credited','partial','review') AND phase IN ('inspect','buyer_dispute','seller_response','resolve','credit','confirm_credit','released_credit')",
            name="ck_wallet_refund",
        ),
        Index("ix_wallet_refund_due", "state", "next_at"),
    )


class WalletCredit(Base):
    __tablename__ = "buyer_wallet_credits"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    refund_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_wallet_refunds.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    buyer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    binding_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    environment = Column(String(8), nullable=False)
    merchant_id = Column(BigInteger, nullable=False)
    provider_id = Column(String(24), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    record_digest = Column(String(64), nullable=False)
    encrypted_record = Column(Text, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    journal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_journals.id", ondelete="RESTRICT"),
    )
    __table_args__ = (
        UniqueConstraint(
            "environment",
            "merchant_id",
            "provider_id",
            name="uq_wallet_credit_provider",
        ),
        CheckConstraint(
            "environment IN ('test','live') AND merchant_id>0 AND amount_minor>0",
            name="ck_wallet_credit_scope",
        ),
    )


class WalletBank(Base):
    __tablename__ = "buyer_wallet_banks"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    buyer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    binding_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    ciphertext = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    confirmed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("buyer_id", "client_id", name="uq_wallet_bank_command"),
        CheckConstraint(
            "state IN ('resolving','resolved','confirmed','review')",
            name="ck_wallet_bank_state",
        ),
    )


class WalletWithdrawal(Base):
    __tablename__ = "buyer_wallet_withdrawals"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    reference = Column(String(32), nullable=False, unique=True)
    buyer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    binding_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    bank_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_wallet_banks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    bank_digest = Column(String(64), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    fee_minor = Column(BigInteger)
    reserved_minor = Column(BigInteger, nullable=False)
    state = Column(String(24), nullable=False)
    reason = Column(String(64))
    provider_id = Column(String(24))
    record_digest = Column(String(64))
    encrypted_record = Column(Text)
    quote_version = Column(String(64))
    expires_at = Column(DateTime(timezone=True), nullable=False)
    confirmed_at = Column(DateTime(timezone=True))
    confirmation_id = Column(UUID(as_uuid=True), unique=True)
    submitted_at = Column(DateTime(timezone=True))
    paid_at = Column(DateTime(timezone=True))
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    attempts = Column(Integer, nullable=False, default=0)
    event_id = Column(
        UUID(as_uuid=True), ForeignKey("outbox_events.id", ondelete="RESTRICT")
    )
    recovery_id = Column(
        UUID(as_uuid=True), ForeignKey("persisted_deadlines.id", ondelete="RESTRICT")
    )
    next_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("buyer_id", "client_id", name="uq_wallet_withdrawal_command"),
        CheckConstraint(
            "amount_minor>=100000 AND reserved_minor>=amount_minor AND (fee_minor IS NULL OR fee_minor>=0) AND state IN ('quoting','quote_unknown','quoted','confirmed','submitting','unknown','pending','succeeded','failed','reversed','review','expired')",
            name="ck_wallet_withdrawal",
        ),
        CheckConstraint(
            "state NOT IN ('confirmed','submitting','unknown','pending','succeeded','reversed') OR (confirmed_at IS NOT NULL AND confirmation_id IS NOT NULL AND fee_minor IS NOT NULL AND reserved_minor=amount_minor+fee_minor)",
            name="ck_wallet_withdrawal_consent",
        ),
        CheckConstraint(
            "state<>'reversed' OR (submitted_at IS NOT NULL AND paid_at IS NOT NULL AND provider_id IS NOT NULL AND record_digest IS NOT NULL AND encrypted_record IS NOT NULL AND reason='provider_reversal')",
            name="ck_wallet_withdrawal_reversal",
        ),
        Index("ix_wallet_withdrawal_due", "state", "next_at"),
    )


class WalletObservation(Base):
    __tablename__ = "buyer_wallet_observations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    withdrawal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_wallet_withdrawals.id", ondelete="RESTRICT"),
        index=True,
    )
    refund_id = Column(
        UUID(as_uuid=True),
        ForeignKey("buyer_wallet_refunds.id", ondelete="RESTRICT"),
        index=True,
    )
    phase = Column(String(24), nullable=False)
    record_digest = Column(String(64), nullable=False)
    encrypted_record = Column(Text, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint(
            "(withdrawal_id IS NULL) <> (refund_id IS NULL)",
            name="ck_wallet_observation_target",
        ),
    )
