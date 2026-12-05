"""store models."""

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    FetchedValue,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from api.v1.app.enums.enums import StoreStatus
from api.v1.app.user.models.user_model import User
from api.v1.database.db import Base


class Store(Base):
    """store model."""

    __tablename__ = "stores"

    # Primary Key
    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Unique store ID.",
    )

    accepting_orders = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    business_hours = Column(JSONB, nullable=False, default=dict, server_default="{}")
    merchant_presence = Column(
        String(16), nullable=False, default="away", server_default="away"
    )
    verification_state = Column(
        String(24), nullable=False, default="unverified", server_default="unverified"
    )

    slug = Column(
        String(128), nullable=False, unique=True, server_default=FetchedValue()
    )

    # Store Basic Information
    store_name = Column(
        String(100), unique=True, nullable=False, comment="Store name, must be unique."
    )
    description = Column(Text, nullable=True, comment="Optional store description.")
    owner_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        comment="Links to the User who owns the store.",
    )
    logo_url = Column(String(255), nullable=True, comment="Optional logo URL.")
    address = Column(
        String(250), nullable=False, comment="This holds the address of the store"
    )  # location was declared twice and since this holds the address, it looks good to just call it address.

    # Store Status
    store_status = Column(
        Enum(StoreStatus),
        default=StoreStatus.ACTIVE,
        nullable=False,
        comment="Store status (active/inactive/suspended).",
    )

    # Timestamps
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Store creation timestamp.",
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="Store last updated timestamp.",
    )
    deleted_at = Column(
        DateTime(timezone=True), nullable=True, comment="Soft delete timestamp."
    )

    # Deletion Reason
    delete_reason = Column(Text, nullable=True, comment="Reason for store deletion.")

    # Store location
    location = Column(String(255), nullable=False, comment="Store's physical location.")

    # Optional merchant-supplied discovery facts; never inferred from addresses.
    discovery_state = Column(String(20), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    # Relationships
    owner = relationship(User, back_populates="stores")  # Remove uselist=False
    products = relationship(
        "Product", back_populates="store", cascade="all, delete-orphan"
    )  # A store can have multiple products

    # Indexes for fast lookups
    __table_args__ = (
        Index("idx_stores_owner", "owner_id"),
        Index(
            "uq_store_current_owner",
            "owner_id",
            unique=True,
            postgresql_where=deleted_at.is_(None),
        ),
        Index("idx_stores_status", "store_status"),
    )
