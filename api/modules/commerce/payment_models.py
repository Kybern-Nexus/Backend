"""Provider-neutral coordination records; no HTTP funding or custody adapter."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    Index,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Numeric,
    BigInteger,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class OrderAgreement(Base):
    __tablename__ = "commerce_order_agreements"
    agreement_id = Column(
        UUID(as_uuid=True), ForeignKey("negotiation_agreements.id"), primary_key=True
    )
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class PaymentAttempt(Base):
    __tablename__ = "commerce_payment_attempts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    provider = Column(String(60), nullable=False)
    reference = Column(String(80), nullable=False)
    quote = Column(JSONB, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    state = Column(String(24), nullable=False, default="created")
    settled_terms = Column(JSONB)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        Index("ix_payment_attempt_due", "state", "expires_at", "id"),
        UniqueConstraint("order_id", "client_id", name="uq_payment_command"),
        UniqueConstraint("provider", "reference", name="uq_payment_provider_reference"),
        CheckConstraint(
            "state IN ('created','pending','unknown','failed','confirmed','review','refund_required','refunded')",
            name="ck_payment_attempt_state",
        ),
        CheckConstraint("expires_at>created_at", name="ck_payment_attempt_expiry"),
    )


class PaymentReceipt(Base):
    __tablename__ = "commerce_payment_receipts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    outcome = Column(String(16), nullable=False)
    charge_id = Column(String(100), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_payment_receipt"),
        Index("ix_payment_receipt_charge", "provider", "charge_id"),
        CheckConstraint(
            "outcome IN ('captured','failed','refunded')",
            name="ck_payment_receipt_outcome",
        ),
        CheckConstraint(
            "amount_minor>=0 AND amount_minor<=9007199254740991",
            name="ck_payment_receipt_amount",
        ),
    )


class StockAllocation(Base):
    __tablename__ = "commerce_stock_allocations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    variant_id = Column(
        UUID(as_uuid=True), ForeignKey("catalog_variants.id"), nullable=False
    )
    quantity_base = Column(Numeric(24, 6), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "variant_id", name="uq_order_stock_allocation"),
        CheckConstraint(
            "quantity_base>0 AND quantity_base<=1000000000000",
            name="ck_stock_allocation_quantity",
        ),
    )


class PaymentRecovery(Base):
    __tablename__ = "commerce_payment_recoveries"
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    charge_id = Column(String(100), primary_key=True)
    currency = Column(String(3), nullable=False)
    kind = Column(String(24), nullable=False)
    reason = Column(String(60), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    state = Column(String(16), nullable=False, default="open")
    created_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "kind IN ('refund_required','manual_review')",
            name="ck_payment_recovery_kind",
        ),
        CheckConstraint(
            "state IN ('open','resolved')", name="ck_payment_recovery_state"
        ),
        CheckConstraint("amount_minor>=0", name="ck_payment_recovery_amount"),
    )
