from uuid import uuid4
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class BrowserSession(Base):
    __tablename__ = "browser_sessions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    csrf_nonce = Column(UUID(as_uuid=True), nullable=False, default=uuid4)
    authenticated_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    idle_expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    version = Column(Integer, nullable=False, default=1)
    strength = Column(String(32), nullable=False)


class RefreshCredential(Base):
    __tablename__ = "browser_refresh_credentials"
    digest = Column(String(64), primary_key=True)
    session_id = Column(
        UUID(as_uuid=True),
        ForeignKey("browser_sessions.id"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
    successor_digest = Column(String(64))


class OAuthAttempt(Base):
    __tablename__ = "browser_oauth_attempts"
    state_digest = Column(String(64), primary_key=True)
    browser_digest = Column(String(64), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
    completed_session_id = Column(UUID(as_uuid=True), ForeignKey("browser_sessions.id", ondelete="SET NULL"))


class OAuthIdentity(Base):
    __tablename__ = "browser_oauth_identities"
    subject = Column(String(255), primary_key=True)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, unique=True
    )


class OAuthLinkIntent(Base):
    __tablename__ = "browser_oauth_link_intents"
    token_digest = Column(String(64), primary_key=True)
    browser_digest = Column(String(64), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = Column(String(255), nullable=False)
    email = Column(String(320), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))


from sqlalchemy.dialects.postgresql import JSONB


class IdentityCart(Base):
    __tablename__ = "identity_carts"
    owner_id = Column(UUID(as_uuid=True), primary_key=True)
    items = Column(JSONB, nullable=False, default=list)


class SecurityAction(Base):
    __tablename__ = "browser_security_actions"
    token_digest = Column(String(64), primary_key=True)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    purpose = Column(String(24), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
