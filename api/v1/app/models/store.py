from datetime import datetime
import uuid
from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from enum import Enum as PyEnum
from sqlalchemy.sql import func
from ...database.db import Base


class StoreStatus(PyEnum):
    ACTIVE = 'active'
    INACTIVE = 'inactive'
    SUSPENDED = 'suspended'


class Store(Base):
    __tablename__ = 'stores'

    # Primary key using UUID
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Basic store information
    store_name = Column(String(100), unique=True, nullable=False, comment="Store name, must be unique.")
    description = Column(Text, nullable=True, comment="Optional store description.")
    owner_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False, comment="Links to the User who owns the store.")
    logo_url = Column(String(255), nullable=True, comment="Optional logo URL.")

    # Store status using Enum
    store_status = Column(
        Enum(StoreStatus),
        default=StoreStatus.ACTIVE,
        nullable=False,
        comment="Store status (active/inactive/suspended)."
    )

    # Timestamps for tracking
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, default=datetime.now)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), default=datetime.now)
    deleted_at = Column(DateTime(timezone=True), nullable=True, comment="Soft delete timestamp.")

    # Relationship with User model
    owner = relationship("User", back_populates="stores")

    # Indexes
    __table_args__ = (
        Index('idx_stores_owner', 'owner_id'),
        Index('idx_stores_status', 'store_status'),
    )