from uuid import uuid4
from sqlalchemy import (
    Column,
    Index,
    Integer,
    CheckConstraint,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class Cart(Base):
    __tablename__ = "commerce_carts"
    owner_id = Column(UUID(as_uuid=True), primary_key=True)
    revision = Column(Integer, nullable=False, default=0)
    items = Column(JSONB, nullable=False, default=list)
    __table_args__ = (CheckConstraint("revision>=0", name="ck_commerce_cart_revision"),)


class CheckoutReview(Base):
    """Immutable merchandise review; never payment authority or a stock hold."""

    __tablename__ = "commerce_checkout_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    buyer_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    request = Column(JSONB, nullable=False)
    snapshot = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("buyer_id", "client_id", name="uq_checkout_review_command"),
        CheckConstraint("expires_at>created_at", name="ck_checkout_review_expiry"),
        Index("ix_checkout_reviews_expiry", "expires_at", "id"),
    )


class FulfilmentSettings(Base):
    __tablename__ = "store_fulfilment_settings"
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        primary_key=True,
    )
    revision = Column(Integer, nullable=False, default=0)
    config = Column(JSONB, nullable=False)
    __table_args__ = (CheckConstraint("revision>=0", name="ck_fulfilment_revision"),)
