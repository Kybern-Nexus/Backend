"""Durable unpaid checkout submissions; no payment or fulfilment authority."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    DateTime,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class CheckoutOrder(Base):
    __tablename__ = "commerce_checkout_orders"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_reviews.id"),
        nullable=False,
        unique=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    reference = Column(String(32), nullable=False, unique=True)
    status = Column(String(20), nullable=False, default="unpaid")
    snapshot = Column(JSONB, nullable=False)
    financial_terms = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("buyer_id", "client_id", name="uq_checkout_order_command"),
        CheckConstraint(
            "status IN ('unpaid','cancelled','expired','payment_pending','paid','refund_required','refunded')",
            name="ck_checkout_order_status",
        ),
        CheckConstraint("expires_at>created_at", name="ck_checkout_order_expiry"),
        Index("ix_checkout_orders_buyer_created", "buyer_id", "created_at", "id"),
        Index("ix_checkout_orders_expiry", "expires_at"),
    )
