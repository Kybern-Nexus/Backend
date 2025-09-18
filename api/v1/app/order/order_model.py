"""order model."""
#!/usr/bin/python3

import uuid
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    Enum,
    DECIMAL,
    DateTime,
    Index,
    Boolean,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from api.v1.app.models.enums import OrderStatus, DeliveryStatus, PaymentStatus
from api.v1.database.db import Base


class Order(Base):
    """order model class."""

    __tablename__ = "orders"

    order_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
        comment="Links to the User who owns the order.",
    )
    total_amount = Column(
        DECIMAL(10, 2), nullable=False, comment="Total cost of all purchased items."
    )
    payment_details = Column(
        JSONB, nullable=False, comment="order payment details as JSON."
    )
    delivery_address = Column(String, nullable=False)
    seller_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), comment="The seller identifier"
    )
    items = Column(JSONB, nullable=False, comment="dict of product details.")

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Order creation timestamp.",
    )

    order_status = Column(
        Enum(OrderStatus), default=OrderStatus.pending.name, nullable=False, index=True
    )
    delivery_status = Column(
        Enum(DeliveryStatus), default=DeliveryStatus.pending.name, nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="Order last updated timestamp.",
    )
    payment_status = Column(
        Enum(PaymentStatus), default=OrderStatus.pending.name, nullable=False
    )
    is_deleted = Column(Boolean, default=False, nullable=False, comment="Soft delete.")
    is_cancelled = Column(Boolean, default=False, nullable=False)
    cancellation_reason = Column(
        JSONB, nullable=True, comment="Reason for order cancellation."
    )

    __table_args__ = (
        Index("idx_orders_user", "user_id"),  # Index for user_id
        Index("idx_orders_status", "order_status"),  # Index for order_status
    )
