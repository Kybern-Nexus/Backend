import uuid
from datetime import datetime

from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .enums import StoreStatus
from ...database.db import Base


class Store(Base):
    __tablename__ = 'stores'

    # Primary Key
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, nullable=False, comment="Unique store ID.")

    # Store Basic Information
    store_name = Column(String(100), unique=True, nullable=False, comment="Store name, must be unique.")
    description = Column(Text, nullable=True, comment="Optional store description.")
    owner_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False, comment="Links to the User who owns the store.")
    logo_url = Column(String(255), nullable=True, comment="Optional logo URL.")
    location = Column(String(250), nullable=False, comment="This holds the address of the store")

    # Store Status
    store_status = Column(
        Enum(StoreStatus),
        default=StoreStatus.ACTIVE,
        nullable=False,
        comment="Store status (active/inactive/suspended)."
    )

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, default=datetime.now, comment="Store creation timestamp.")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), default=datetime.now, comment="Store last updated timestamp.")
    deleted_at = Column(DateTime(timezone=True), nullable=True, comment="Soft delete timestamp.")

    owner = relationship("User", back_populates="store")  # User can own only one store
    products = relationship("Product", back_populates="store", cascade="all, delete-orphan")  # A store can have multiple products

    # Store location
    location = Column(String(255), nullable=False, comment="Store's physical location.")

    # Relationship with User model
    owner = relationship("User", back_populates="stores")

    # This line establishes a relationship between the User and the Product, so we can get the products created by
    # a user with one query like:
    # result = session.query(Product).all()
    # product = relationship("Product", back_populates="store", cascade="all, delete-orphan")

    # Indexes for fast lookups
    __table_args__ = (
        Index('idx_stores_owner', 'owner_id'),
        Index('idx_stores_status', 'store_status'),
    )
