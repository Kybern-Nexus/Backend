"""Immutable accounting records; balances describe provider-held proceeds, not wallets."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    DateTime,
    BigInteger,
    Integer,
    Numeric,
    Boolean,
    CheckConstraint,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base

ACCOUNTS = (
    "provider_clearing",
    "provider_unallocated",
    "seller_held",
    "seller_disputed",
    "seller_available",
    "seller_processing",
    "commission_pending",
    "fulfilment_pending",
    "provider_fees_payable",
    "taxes_payable",
)
SELLER_ACCOUNTS = (
    "seller_held",
    "seller_disputed",
    "seller_available",
    "seller_processing",
)


class LedgerJournal(Base):
    __tablename__ = "commerce_ledger_journals"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_key = Column(String(64), nullable=False, unique=True)
    fingerprint = Column(String(64), nullable=False)
    provenance = Column(JSONB, nullable=False)
    kind = Column(String(24), nullable=False)
    provider = Column(String(60), nullable=False)
    currency = Column(String(3), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    entry_count = Column(Integer, nullable=False)
    effective_at = Column(DateTime(timezone=True), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    sealed = Column(Boolean, nullable=False, default=False)
    __table_args__ = (
        Index("ix_ledger_provider_recorded", "provider", "recorded_at", "id"),
        CheckConstraint("currency='NGN'", name="ck_ledger_currency"),
        CheckConstraint(
            "kind IN ('funding','refund','sale_allocation','proceeds_transfer','payout_settlement','payout_reversal','payout_failure')",
            name="ck_ledger_kind",
        ),
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991", name="ck_ledger_amount"
        ),
        CheckConstraint(
            "entry_count>=2 AND entry_count<=5000", name="ck_ledger_entry_count"
        ),
    )


class LedgerItem(Base):
    __tablename__ = "commerce_ledger_items"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="CASCADE"),
        nullable=False,
    )
    line_key = Column(UUID(as_uuid=True), nullable=False)
    quantity = Column(Numeric(24, 6), nullable=False)
    terms = Column(JSONB, nullable=False)
    commission_basis_minor = Column(BigInteger, nullable=False)
    paid_merchandise_minor = Column(BigInteger, nullable=False)
    commission_minor = Column(BigInteger, nullable=False)
    provider_fee_minor = Column(BigInteger, nullable=False)
    buyer_tax_minor = Column(BigInteger, nullable=False)
    seller_tax_minor = Column(BigInteger, nullable=False)
    fulfilment_minor = Column(BigInteger, nullable=False)
    seller_net_minor = Column(BigInteger, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "line_key", name="uq_ledger_order_item"),
        CheckConstraint(
            "quantity>0 AND quantity<=1000000000000", name="ck_ledger_quantity"
        ),
        CheckConstraint(
            "commission_basis_minor>=paid_merchandise_minor AND commission_basis_minor<=9007199254740991",
            name="ck_ledger_item_basis",
        ),
        CheckConstraint(
            "paid_merchandise_minor>=0 AND commission_minor>=0 AND provider_fee_minor>=0 AND buyer_tax_minor>=0 AND seller_tax_minor>=0 AND fulfilment_minor>=0 AND seller_net_minor>=0",
            name="ck_ledger_item_nonnegative",
        ),
        CheckConstraint(
            "seller_net_minor+commission_minor+provider_fee_minor+seller_tax_minor=paid_merchandise_minor",
            name="ck_ledger_item_conservation",
        ),
        CheckConstraint(
            "paid_merchandise_minor::numeric+buyer_tax_minor+fulfilment_minor<=9007199254740991",
            name="ck_ledger_item_bound",
        ),
    )


class LedgerEntry(Base):
    __tablename__ = "commerce_ledger_entries"
    journal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_journals.id", ondelete="CASCADE"),
        primary_key=True,
    )
    ordinal = Column(Integer, primary_key=True)
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        index=True,
    )
    account = Column(String(32), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    __table_args__ = (
        CheckConstraint("ordinal>0 AND ordinal<=5000", name="ck_ledger_ordinal"),
        CheckConstraint(
            "amount_minor<>0 AND amount_minor BETWEEN -9007199254740991 AND 9007199254740991",
            name="ck_ledger_entry_amount",
        ),
        CheckConstraint(
            "account IN (" + ",".join("'" + a + "'" for a in ACCOUNTS) + ")",
            name="ck_ledger_account",
        ),
    )


class LedgerReconciliation(Base):
    __tablename__ = "commerce_ledger_reconciliations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    provider = Column(String(60), nullable=False)
    statement_id = Column(String(100), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    report = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "provider", "statement_id", name="uq_ledger_provider_statement"
        ),
        CheckConstraint("window_end>window_start", name="ck_ledger_statement_window"),
    )
