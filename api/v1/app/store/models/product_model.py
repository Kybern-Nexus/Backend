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
    Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from api.v1.app.enums.enums import ProductStatus, CounterStrategy
from api.v1.database.db import Base
from api.v1.app.store.models.store_model import Store
# No need to import Category here if we use string relationship, 
# but we need it for the ForeignKey to be recognized properly in some setups.
# from api.v1.app.store.models.category_model import Category

class Product(Base):
    """product model class."""

    __tablename__ = "products"

    # Primary key using UUID
    product_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Basic product information
    name = Column(String(100), nullable=False, index=True)
    image_url = Column(Text, nullable=True) # Kept for backward compatibility
    description = Column(Text, nullable=True)
    price = Column(Integer, nullable=False)
    discount_price = Column(Integer, nullable=True)
    discount_percentage = Column(Integer, nullable=True, index=True)
    
    stock = Column(Integer, default=0)
    
    # Category linkage
    category_id = Column(UUID(as_uuid=True), ForeignKey("categories.id"), nullable=True)
    category = Column(String(50), nullable=True) # Keeping original field for now for compatibility
    
    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id"),
        nullable=False,
    )
    sku = Column(
        String(30), nullable=False, unique=True, index=True
    )
    
    # Negotiation
    negotiable = Column(Boolean, default=False, nullable=False)
    least_accepted_price = Column(Integer, nullable=True)
    auto_counter_enabled = Column(Boolean, default=True, nullable=False)
    
    # Status & Strategy
    product_status = Column(
        Enum(ProductStatus),
        default=ProductStatus.available.name,
        nullable=False,
    )
    counter_strategy = Column(
        Enum(CounterStrategy),
        default=CounterStrategy.conservative.name,
        nullable=True,
    )

    # Modern Features
    is_featured = Column(Boolean, default=False, index=True)
    featured_priority = Column(Integer, default=0)
    
    tags = Column(JSONB, nullable=True)
    attributes = Column(JSONB, nullable=True)
    
    # Metrics
    sales_count = Column(Integer, default=0, index=True)
    views_count = Column(Integer, default=0)
    
    # Sales/Promotion
    flash_sale_end = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    store = relationship("Store", back_populates="products")
    negotiations = relationship("Negotiation", back_populates="product")
    category_rel = relationship("Category", back_populates="products")
    images = relationship("ProductImage", back_populates="product", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("sku", name="uq_product_sku"),
        Index("idx_product_name_trgm", name, postgresql_ops={"name": "gin_trgm_ops"}, postgresql_using="gin"),
    )
