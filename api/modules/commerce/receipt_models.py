"""Immutable item receipt acknowledgments and fail-closed release review evidence."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    Integer,
    ForeignKey,
    String,
    DateTime,
    Numeric,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class ReceiptConfirmation(Base):
    __tablename__ = "commerce_receipt_confirmations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    handover_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_fulfilment_lifecycle.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_receipt_command"),
    )


class ReceiptItem(Base):
    __tablename__ = "commerce_receipt_items"
    receipt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_receipt_confirmations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    quantity = Column(Numeric(24, 6), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "quantity>0 AND quantity<=1000000000000", name="ck_receipt_quantity"
        ),
    )


class ReleaseReview(Base):
    __tablename__ = "commerce_release_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id = Column(UUID(as_uuid=True), nullable=False)
    cause = Column(String(16), nullable=False)
    blockers = Column(JSONB, nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "order_id", "cause", "source_id", name="uq_release_review_source"
        ),
        CheckConstraint(
            "cause IN ('receipt','deadline')", name="ck_release_review_cause"
        ),
    )


class ReceiptReminder(Base):
    __tablename__ = "commerce_receipt_reminders"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    handover_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_fulfilment_lifecycle.id", ondelete="CASCADE"),
        nullable=False,
    )
    stage = Column(Integer, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    confirmation_due_at = Column(DateTime(timezone=True), nullable=False)
    state = Column(String(32), nullable=False)
    reason = Column(String(32))
    items = Column(JSONB, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("handover_id", "stage", name="uq_receipt_reminder_stage"),
        CheckConstraint(
            "stage IN (24,48) AND state IN ('suppressed','awaiting_notifications')",
            name="ck_receipt_reminder_state",
        ),
    )
