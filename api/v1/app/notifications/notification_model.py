"""notifications module."""

from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from api.v1.database.db import Base


class Notification(Base):
    """notification model."""

    __tablename__ = "notifications"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="Unique identifier for the notification",
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        comment="ID of the user receiving the notification",
    )
    title = Column(String(150), nullable=False, comment="Title of the notification")
    href = Column(String(256), nullable=True)
    body = Column(String(500), nullable=False, comment="Content of the notification")
    type = Column(
        String(50),
        nullable=True,
        comment="What type of notification is it, e.g system, negotiation",
    )  # e.g., negotiation, system
    read = Column(
        Boolean,
        default=False,
        comment="Indicates whether the notification has been read by the user",
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Timestamp when the notification was created",
    )
