#!/usr/bin/python3


import uuid
from datetime import datetime

from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .enums import ProductStatus
from ...database.db import Base


class Product(Base):
    __tablename__ = 'products'

    product_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    name = Column(String(100), nullable=False, comment="Product name and it's required")
    image_url = Column(Text, nullable=False, comment="Product image and it's required")
    description = Column(Text, nullable=True, comment="Optional product description.")
    price = Column(Integer, nullable=False, comment="The price of the product.")
    stock = Column(Integer, comment="How many of the product is in the store. It's optional.")
    category = Column(String(50), nullable=False, comment="The category the product belongs to.")
    store_id = Column(UUID(as_uuid=True), ForeignKey('stores.id'), nullable=False, comment="Links to the Store.")
    owner_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False, comment="Links to the User who owns the product.")

    product_status = Column(
        Enum(ProductStatus),
        default=ProductStatus.available.name,
        nullable=False,
        comment="Store status (available/unavailable/limited)."
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, default=datetime.now)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), default=datetime.now)
    deleted_at = Column(DateTime(timezone=True), comment="Soft delete timestamp.")

    # Relationship with Store and User models
    store = relationship("Store", back_populates="products")
