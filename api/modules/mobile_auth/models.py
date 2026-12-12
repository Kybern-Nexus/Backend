"""Dedicated session & rotating refresh credential models for native mobile clients."""

from uuid import uuid4
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class MobileSession(Base):
    __tablename__ = "mobile_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    device_id = Column(String(128), nullable=False, default="unknown")
    platform = Column(String(16), nullable=False, default="unknown")
    created_at = Column(DateTime(timezone=True), nullable=False)
    authenticated_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    idle_expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    version = Column(Integer, nullable=False, default=1)

    @property
    def strength(self):
        # Native sessions are currently issued only after password verification.
        return "password"


class MobileRefreshCredential(Base):
    __tablename__ = "mobile_refresh_credentials"

    digest = Column(String(64), primary_key=True)
    session_id = Column(
        UUID(as_uuid=True),
        ForeignKey("mobile_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
    successor_digest = Column(String(64))
