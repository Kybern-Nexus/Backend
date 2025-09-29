#!/usr/bin/python3


import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    Text,
    ForeignKey,
    DateTime,
    Enum,
    Boolean,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from api.v1.app.enums.enums import ProductStatus, CounterStrategy
from api.v1.database.db import Base
from api.v1.app.store.models.store_model import Store

class Product(Base):
    """product model class."""

    __tablename__ = "products"

    # Primary key using UUID
    product_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Basic store information
    name = Column(String(100), nullable=False, comment="Product name and it's required")
    image_url = Column(Text, nullable=False, comment="Product image and it's required")
    description = Column(Text, nullable=True, comment="Optional product description.")
    price = Column(Integer, nullable=False, comment="The price of the product.")
    stock = Column(
        Integer, comment="How many of the product is in the store. It's optional."
    )
    category = Column(
        String(50), nullable=False, comment="The category the product belongs to."
    )
    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        comment="Links to the User who owns the store.",
    )
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id"),
        nullable=False,
        comment="Links the Store which the product is uploaded",
    )
    sku = Column(
        String(30), nullable=False, unique=True, comment="Unique SKU for the product"
    )
    negotiable = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Indicates if the product price is negotiable.",
    )
    least_accepted_price = Column(
        Integer, nullable=True, comment="Minimum price for negotiable products."
    )
    auto_counter_enabled = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Enable auto-counter offers instead of manual seller intervention.",
    )
    # Store status using Enum
    product_status = Column(
        Enum(ProductStatus),
        default=ProductStatus.available.name,
        nullable=False,
        comment="Store status (available/unavailable/limited).",
    )
    counter_strategy = Column(
        Enum(CounterStrategy),
        default=CounterStrategy.conservative.name,
        nullable=True,
        comment="Auto-counter behavior strategy (conservative, aggressive, fixed_step)",
    )

    # Timestamps for tracking
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        default=datetime.now,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        default=datetime.now,
    )
    deleted_at = Column(DateTime(timezone=True), comment="Soft delete timestamp.")

    # Relationship with Store model
    store = relationship("Store", back_populates="products")
    negotiations = relationship("Negotiation", back_populates="product")
    __table_args__ = (UniqueConstraint("sku", name="uq_product_sku"),)
