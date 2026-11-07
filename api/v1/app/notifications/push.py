"""Encrypted, session-bound Web Push registration; no external I/O here."""

import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID as UUIDValue
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    EllipticCurvePublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column, DateTime, ForeignKey, String, Text, select
from sqlalchemy.dialects.postgresql import UUID, insert

from api.infrastructure.identity.models import BrowserSession
from api.v1.database.db import Base
from api.v1.utils.config import settings


class PushSubscription(Base):
    __tablename__ = "notification_push_subscriptions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    endpoint_digest = Column(String(64), nullable=False, unique=True)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id = Column(
        UUID(as_uuid=True),
        ForeignKey("browser_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    encrypted_subscription = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


def decode(value):
    if not value or any(
        c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        for c in value
    ):
        raise ValueError("Invalid URL-safe key")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(max_length=90)
    auth: str = Field(max_length=24)

    @field_validator("p256dh")
    @classmethod
    def public_key(cls, value):
        EllipticCurvePublicKey.from_encoded_point(SECP256R1(), decode(value))
        if len(decode(value)) != 65:
            raise ValueError("Expected uncompressed P-256 key")
        return value

    @field_validator("auth")
    @classmethod
    def auth_key(cls, value):
        if len(decode(value)) != 16:
            raise ValueError("Expected 16-byte authentication key")
        return value


class SubscriptionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=20, max_length=4096)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def valid_endpoint(cls, value):
        validate_endpoint(value)
        return value


class RegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subscription: SubscriptionInput
    registration_token: UUIDValue


def validate_endpoint(value):
    try:
        url = urlsplit(value)
        allowed = settings.WEB_PUSH_ALLOWED_HOSTS
        if (
            url.scheme != "https"
            or url.hostname not in allowed
            or url.port not in (None, 443)
            or url.username
            or url.password
            or url.fragment
            or not url.path
            or url.path == "/"
            or any(ord(c) <= 32 or ord(c) >= 127 for c in value)
            or "\\" in value
        ):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Unsupported push service endpoint") from None


def keyring():
    try:
        raw = json.loads(settings.WEB_PUSH_ENCRYPTION_KEYS.get_secret_value())
        keys = {k: base64.b64decode(v, validate=True) for k, v in raw.items()}
        if (
            not keys
            or settings.WEB_PUSH_ACTIVE_KEY_ID not in keys
            or any(len(v) != 32 for v in keys.values())
        ):
            raise ValueError()
        return keys
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(503, "Browser notifications are not configured") from None


def configuration():
    from api.modules.notifications.web_push import configured

    try:
        keyring()
        raw = decode(settings.WEB_PUSH_VAPID_PUBLIC_KEY)
        EllipticCurvePublicKey.from_encoded_point(SECP256R1(), raw)
        if len(raw) != 65 or not settings.WEB_PUSH_REGISTRATION_ENABLED:
            raise ValueError()
    except (HTTPException, ValueError):
        return {
            "available": False,
            "delivery_available": configured(),
            "public_key": None,
        }
    return {
        "available": True,
        "delivery_available": configured(),
        "public_key": settings.WEB_PUSH_VAPID_PUBLIC_KEY,
    }


def binding(row):
    return f"push:v1:{row.id}:{row.user_id}:{row.session_id}:{row.endpoint_digest}".encode()


def seal(row, body):
    keys = keyring()
    kid = settings.WEB_PUSH_ACTIVE_KEY_ID
    nonce = os.urandom(12)
    ciphertext = AESGCM(keys[kid]).encrypt(
        nonce, body.model_dump_json().encode(), binding(row)
    )
    return json.dumps(
        {"key": kid, "data": base64.b64encode(nonce + ciphertext).decode()}
    )


def open_subscription(row):
    try:
        envelope = json.loads(row.encrypted_subscription)
        raw = base64.b64decode(envelope["data"], validate=True)
        plaintext = AESGCM(keyring()[envelope["key"]]).decrypt(
            raw[:12], raw[12:], binding(row)
        )
        # Revalidate host allowlist even for data encrypted before a config change.
        return SubscriptionInput.model_validate_json(plaintext)
    except (HTTPException, ValueError, KeyError, TypeError, InvalidTag):
        raise HTTPException(
            503, "Browser subscription is temporarily unavailable"
        ) from None


def live_session(db, user_id, session_id):
    now = datetime.now(UTC)
    row = db.scalar(
        select(BrowserSession).where(BrowserSession.id == session_id).with_for_update()
    )
    if (
        not row
        or row.user_id != user_id
        or row.revoked_at
        or row.expires_at <= now
        or row.idle_expires_at <= now
    ):
        raise HTTPException(401, "Sign in again to manage browser notifications")
    return row


def subscription_status(db, user_id, session_id):
    session = live_session(db, user_id, session_id)
    enabled = (
        db.scalar(
            select(PushSubscription.id)
            .where(
                PushSubscription.user_id == user_id,
                PushSubscription.session_id == session_id,
            )
            .limit(1)
        )
        is not None
    )
    return {
        **configuration(),
        "registered": enabled,
        "registration_token": str(session.csrf_nonce),
    }


def subscribe(db, user_id, session_id, body):
    live_session(db, user_id, session_id)
    if not configuration()["available"]:
        raise HTTPException(503, "Browser notifications are not configured")
    digest = hashlib.sha256(body.endpoint.encode()).hexdigest()
    ident = uuid4()
    candidate = PushSubscription(
        id=ident, endpoint_digest=digest, user_id=user_id, session_id=session_id
    )
    now = datetime.now(UTC)
    db.execute(
        insert(PushSubscription)
        .values(
            id=ident,
            endpoint_digest=digest,
            user_id=user_id,
            session_id=session_id,
            encrypted_subscription=seal(candidate, body),
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=[PushSubscription.endpoint_digest])
    )
    row = db.scalar(
        select(PushSubscription)
        .where(PushSubscription.endpoint_digest == digest)
        .with_for_update()
    )
    if row.user_id != user_id or row.session_id != session_id:
        raise HTTPException(
            409, "Reset browser notifications before enabling them for this sign-in"
        )
    # One subscription per signed-in browser; endpoint rotation replaces the old one.
    db.query(PushSubscription).filter(
        PushSubscription.session_id == session_id, PushSubscription.id != row.id
    ).delete(synchronize_session=False)
    row.encrypted_subscription = seal(row, body)
    row.updated_at = now
    db.flush()
    return {**configuration(), "registered": True}


def unsubscribe(db, user_id, session_id):
    live_session(db, user_id, session_id)
    db.query(PushSubscription).filter(
        PushSubscription.user_id == user_id, PushSubscription.session_id == session_id
    ).delete(synchronize_session=False)
    return {**configuration(), "registered": False}
