"""Provider-scoped payout facts and item earmarks. No bank credentials or wallets."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    BigInteger,
    Boolean,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class EligibilityAttestation(Base):
    __tablename__ = "commerce_payout_eligibility"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False
    )
    provider = Column(String(60), nullable=False)
    beneficiary_token = Column(String(200), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    facts = Column(JSONB, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_payout_eligibility_event"),
        Index(
            "ix_payout_eligibility_scope",
            "store_id",
            "provider",
            "beneficiary_token",
            "observed_at",
        ),
    )


class PayoutRequest(Base):
    __tablename__ = "commerce_payout_requests"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    provider = Column(String(60), nullable=False)
    reference = Column(String(80), nullable=False)
    beneficiary_token = Column(String(200), nullable=False)
    eligibility_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_eligibility.id", ondelete="CASCADE"),
        nullable=False,
    )
    fingerprint = Column(String(64), nullable=False)
    quote = Column(JSONB, nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    fee_minor = Column(BigInteger, nullable=False)
    bank_net_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    state = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    submitted_at = Column(DateTime(timezone=True))
    last_observed_at = Column(DateTime(timezone=True))
    external_operation_id = Column(String(100))
    reconciliation_required = Column(Boolean, nullable=False, default=False)
    restored_at = Column(DateTime(timezone=True))
    returned_minor = Column(BigInteger)
    __table_args__ = (
        UniqueConstraint("store_id", "client_id", name="uq_payout_command"),
        UniqueConstraint("provider", "reference", name="uq_payout_reference"),
        UniqueConstraint(
            "provider", "external_operation_id", name="uq_payout_external_operation"
        ),
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991 AND fee_minor>=0 AND bank_net_minor>0 AND fee_minor+bank_net_minor=amount_minor",
            name="ck_payout_money",
        ),
        CheckConstraint(
            "state IN ('requested','submitting','unknown','pending','succeeded','failed','reversed')",
            name="ck_payout_state",
        ),
    )


class PayoutAllocation(Base):
    __tablename__ = "commerce_payout_allocations"
    payout_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_requests.id", ondelete="CASCADE"),
        primary_key=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    amount_minor = Column(BigInteger, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991",
            name="ck_payout_allocation_amount",
        ),
    )


class PayoutReceipt(Base):
    __tablename__ = "commerce_payout_receipts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    payout_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    outcome = Column(String(16), nullable=False)
    facts = Column(JSONB, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_payout_receipt_event"),
    )


class PayoutConflict(Base):
    __tablename__ = "commerce_payout_conflicts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    payout_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    reason = Column(String(60), nullable=False)
    facts = Column(JSONB)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "payout_id",
            "provider",
            "event_id",
            "fingerprint",
            name="uq_payout_conflict_fact",
        ),
    )
