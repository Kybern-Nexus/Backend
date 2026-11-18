"""Seller debt is non-cash; immutable grants and reserved uses prevent double recovery."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class StoreCredit(Base):
    __tablename__ = "commerce_store_credits"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    buyer_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True
    )
    seller_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    refund_id = Column(
        UUID(as_uuid=True), ForeignKey("buyer_wallet_refunds.id"), unique=True
    )
    settlement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_after_sale_settlements.id"),
        unique=True,
    )
    amount_minor = Column(BigInteger, nullable=False)
    policy = Column(String(60), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991 AND ((refund_id IS NOT NULL)::int+(settlement_id IS NOT NULL)::int)=1",
            name="ck_store_credit_origin",
        ),
    )


class StoreCreditUse(Base):
    __tablename__ = "commerce_store_credit_uses"
    order_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_checkout_orders.id"), primary_key=True
    )
    buyer_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    allocations = Column(JSONB, nullable=False)
    state = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_store_credit_use_store_state", "store_id", "state"),
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991 AND state IN ('reserved','released','consumed')",
            name="ck_store_credit_use",
        ),
    )


class StoreCreditEvent(Base):
    __tablename__ = "commerce_store_credit_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_store_credit_uses.order_id"),
        nullable=False,
    )
    kind = Column(String(16), nullable=False)
    sequence = Column(BigInteger, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "sequence", name="uq_store_credit_event_sequence"),
    )
