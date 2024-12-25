from datetime import datetime
import uuid
from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from enum import Enum as PyEnum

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
    store_name = Column(String(100), unique=True, nullable=False) # Required, must be unique
    description = Column(Text, nullable=True) # Optional text field
    owner_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False) # Links to users table
    logo_url = Column(String(255), nullable=True) # Optional URL field
    
    # Store status using Enum
    store_status = Column(
        Enum(StoreStatus), # Uses custom enum class (active/inactive/suspended)
        default=StoreStatus.ACTIVE,
        nullable=False
    )
    
    # Timestamps for tracking
    created_at = Column(DateTime, default=datetime.now) # Set when created
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now) # Updates automatically

   # Relationship with User model
    owner = relationship("User", back_populates="stores")  # Enables store.owner access

    # Indexes
    __table_args__ = (
        Index('idx_stores_owner', 'owner_id'),
        Index('idx_stores_status', 'store_status'),
    )
