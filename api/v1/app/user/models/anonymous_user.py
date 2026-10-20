"""Locally persisted guest sessions for anonymous carts."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base, SessionLocal
from api.v1.database.transactions import transactional

from api.v1.utils.config import settings
GUEST_COOKIE = "__Host-guest" if settings.ENVIRONMENT == "production" else "anonymous_session"
GUEST_MAX_AGE = 30 * 24 * 60 * 60


class AnonymousSession(Base):
    __tablename__ = "anonymous_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    linked_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    linked_at = Column(DateTime(timezone=True))
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class AnonymousManager:
    @staticmethod
    @transactional
    async def create_user(*, db=None):
        token = secrets.token_urlsafe(32)
        session = AnonymousSession(
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=GUEST_MAX_AGE),
        )
        db.add(session)
        db.flush()
        return {"user": {"id": str(session.id), "is_anonymous": True}}, token

    @staticmethod
    def get_user_id(token):
        if not token:
            raise HTTPException(status_code=401, detail="Sign in or create a guest session first.")
        with SessionLocal() as db:
            session = db.query(AnonymousSession).filter(
                AnonymousSession.token_hash == hashlib.sha256(token.encode()).hexdigest(),
                AnonymousSession.expires_at > datetime.now(timezone.utc),
                AnonymousSession.linked_user_id.is_(None),
            ).first()
            if session is None:
                raise HTTPException(status_code=401, detail="Guest session is invalid or expired.")
            return session.id
