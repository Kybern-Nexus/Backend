"""user models."""

import uuid

from sqlalchemy import Column, String, Boolean, DateTime, Enum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from api.v1.database.db import Base
from api.v1.app.enums.enums import RoleType, AuthProvider
from sqlalchemy.orm import relationship


class User(Base):
    """user model."""

    __tablename__ = "users"

    # Primary Key
    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
        comment="Unique user ID.",
    )

    # User Info
    first_name = Column(String(50), nullable=False, comment="User's first name.")
    last_name = Column(String(50), nullable=False, comment="User's last name.")
    email = Column(
        String(100),
        unique=True,
        index=True,
        nullable=False,
        comment="Unique user email address.",
    )
    hashed_password = Column(
        String(128), nullable=True, comment="Hashed user password."
    )

    # Optional Fields
    photo_url = Column(
        String(250), nullable=True, comment="Optional photo URL for the user."
    )
    phone = Column(String(20), nullable=True, comment="Optional phone number.")

    # Role and Status
    role = Column(
        Enum(RoleType),
        default=RoleType.UNSET,
        nullable=False,
        comment="User role. Default is 'UNSET'.",
    )
    email_verified = Column(
        Boolean,
        default=False,
        nullable=False,
        comment="Indicates if the user's email is verified.",
    )
    auth_provider = Column(
        Enum(AuthProvider),
        default=AuthProvider.EMAIL_PASSWORD,
        nullable=False,
        comment="The authentication provider used for registration.",
    )
    is_active = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="Indicates if the user is active.",
    )

    # Timestamps
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Record creation time.",
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        comment="Record last update time.",
    )
    deleted_at = Column(
        DateTime(timezone=True), nullable=True, comment="Soft delete timestamp."
    )

    # Relationships
    stores = relationship("Store", back_populates="owner", cascade="all, delete-orphan")
