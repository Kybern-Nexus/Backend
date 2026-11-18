"""Versioned merchant terms and private refund coordination; no customer wallet."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class ReturnPolicyVersion(Base):
    __tablename__ = "commerce_return_policies"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision = Column(Integer, nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    terms = Column(JSONB, nullable=False)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("store_id", "revision", name="uq_return_policy_revision"),
        UniqueConstraint("store_id", "client_id", name="uq_return_policy_command"),
    )


class RefundBank(Base):
    __tablename__ = "commerce_refund_banks"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    provider = Column(String(60), nullable=False)
    ciphertext = Column(Text, nullable=False)
    sequence = Column(Integer, nullable=False)
    resolution_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    state = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    confirmed_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_refund_bank_command"),
        UniqueConstraint("order_id", "sequence", name="uq_refund_bank_sequence"),
        CheckConstraint(
            "state IN ('resolving','resolved','confirmed','unavailable')",
            name="ck_refund_bank_state",
        ),
    )


class RefundOperation(Base):
    __tablename__ = "commerce_refund_operations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    source_kind = Column(String(24), nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    provider = Column(String(60), nullable=False)
    reference = Column(String(80), nullable=False)
    bank_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_refund_banks.id"), nullable=False
    )
    plan = Column(JSONB, nullable=False)
    funding = Column(JSONB, nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    fee_minor = Column(BigInteger, nullable=False)
    state = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    buyer_withdrawal_fee_minor = Column(BigInteger, nullable=False, default=0, server_default="0")
    buyer_confirmation_required = Column(Boolean, nullable=False, default=False, server_default="false")
    buyer_fee_confirmation_id = Column(UUID(as_uuid=True))
    buyer_fee_confirmed_at = Column(DateTime(timezone=True))
    bank_paid_at = Column(DateTime(timezone=True))
    bank_net_minor = Column(BigInteger)
    submitted_at = Column(DateTime(timezone=True))
    recovery_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    review_generation = Column(Integer, nullable=False, default=0, server_default="0")
    external_operation_id = Column(String(100))
    last_observed_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_refund_operation_command"),
        UniqueConstraint("provider", "reference", name="uq_refund_reference"),
        UniqueConstraint("buyer_fee_confirmation_id", name="uq_refund_buyer_fee_confirmation"),
        CheckConstraint(
            "source_kind IN ('dispute','cancellation','revised_price') AND amount_minor>0 AND fee_minor>=0 AND state IN ('awaiting_confirmation','prepared','submitting','unknown','pending','succeeded','failed','needs_review','cancelled')",
            name="ck_refund_operation",
        ),
        CheckConstraint("buyer_withdrawal_fee_minor>=0 AND buyer_withdrawal_fee_minor<amount_minor AND (buyer_confirmation_required OR buyer_withdrawal_fee_minor=0) AND (state NOT IN ('prepared','submitting','unknown','pending','succeeded') OR NOT buyer_confirmation_required OR (buyer_fee_confirmed_at IS NOT NULL AND buyer_fee_confirmation_id IS NOT NULL))", name="ck_refund_buyer_fee_consent"),
        Index(
            "uq_active_refund_source",
            "source_kind",
            "source_id",
            unique=True,
            postgresql_where=__import__("sqlalchemy").text("state <> 'cancelled'"),
        ),
    )


class RefundReceipt(Base):
    __tablename__ = "commerce_refund_receipts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    operation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_refund_operations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    outcome = Column(String(24), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_refund_receipt_event"),
    )


class RefundReview(Base):
    __tablename__ = "commerce_refund_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    operation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_refund_operations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    generation = Column(Integer, nullable=False)
    from_state = Column(String(24), nullable=False)
    action = Column(String(24), nullable=False)
    evidence = Column(JSONB, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_refund_review_event"),
        UniqueConstraint(
            "operation_id", "generation", name="uq_refund_review_generation"
        ),
        CheckConstraint(
            "generation>0 AND action IN ('resume_lookup','confirm_paid','close_unpaid')",
            name="ck_refund_review_action",
        ),
    )


class AfterSaleSettlement(Base):
    __tablename__ = "commerce_after_sale_settlements"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_kind = Column(String(24), nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    operation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_refund_operations.id", ondelete="CASCADE"),
    )
    quantity = Column(Numeric(24, 6), nullable=False)
    outcome = Column(String(24), nullable=False)
    data = Column(JSONB, nullable=False)
    settled_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "source_kind", "source_id", "item_id", name="uq_after_sale_item"
        ),
        CheckConstraint(
            "quantity>=0 AND outcome IN ('refunded','kept','repriced')",
            name="ck_after_sale_outcome",
        ),
    )


class NetReleaseBasis(Base):
    __tablename__ = "commerce_net_release_bases"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    settlement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_after_sale_settlements.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    sequence = Column(Integer, nullable=False)
    cumulative_quantity = Column(Numeric(24, 6), nullable=False)
    cumulative_minor = Column(BigInteger, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)


class RefundStockOutcome(Base):
    __tablename__ = "commerce_refund_stock_outcomes"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    settlement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_after_sale_settlements.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    disposition = Column(String(16), nullable=False)
    quantity_base = Column(Numeric(24, 6), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "disposition IN ('restock','do_not_restock') AND quantity_base>0",
            name="ck_refund_stock_outcome",
        ),
    )


class RefundPreparation(Base):
    __tablename__ = "commerce_refund_preparation"
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        primary_key=True,
    )
    generation = Column(String(64), nullable=False)
    attempts = Column(Integer, nullable=False)
    state = Column(String(24), nullable=False)


class RefundSupplement(Base):
    __tablename__ = "commerce_refund_supplements"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_kind = Column(String(24), nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_refund_supplement_event"),
        CheckConstraint("amount_minor>0", name="ck_refund_supplement_amount"),
    )


class ReturnCompletion(Base):
    __tablename__ = "commerce_return_completions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    quantity = Column(Numeric(24, 6), nullable=False)
    evidence_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_return_events.id", ondelete="CASCADE")
    )
    human_decision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_human_events.id", ondelete="CASCADE"),
    )
    completed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "item_id", name="uq_return_completion_item"),
        CheckConstraint(
            "quantity>0 AND ((evidence_id IS NOT NULL)::int+(human_decision_id IS NOT NULL)::int)=1",
            name="ck_return_completion_evidence",
        ),
    )
