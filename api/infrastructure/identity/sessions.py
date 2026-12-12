"""Cookie credentials, transactional rotation and revocation. No network calls."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from uuid import UUID, uuid4
import jwt
from sqlalchemy import select, update
from .models import BrowserSession, RefreshCredential
from api.v1.app.user.models.user_model import User


class InvalidSession(Exception):
    """Public failure is deliberately independent of credential contents."""


@dataclass(frozen=True, repr=False)
class CredentialPair:
    access: str
    refresh: str
    session_id: UUID


def utcnow():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def active(session, now):
    return (
        session
        and session.revoked_at is None
        and session.expires_at > now
        and session.idle_expires_at > now
    )


def eligible(user):
    return user and user.is_active and user.email_verified and user.deleted_at is None


def csrf_token(session, settings):
    message = f"browser-csrf:{session.id}:{session.csrf_nonce}".encode()
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(), message, hashlib.sha256
    ).hexdigest()


def access_token(session, settings, now):
    return jwt.encode(
        {
            "sub": str(session.user_id),
            "sid": str(session.id),
            "ver": session.version,
            "iss": settings.AUTH_TOKEN_ISSUER,
            "aud": settings.AUTH_TOKEN_AUDIENCE,
            "iat": now,
            "exp": min(
                session.expires_at,
                now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
            ),
            "jti": str(uuid4()),
            "typ": "access",
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm="HS256",
    )


def add_refresh(db, session, settings, now):
    secret = secrets.token_urlsafe(48)
    db.add(
        RefreshCredential(
            digest=digest(secret),
            session_id=session.id,
            created_at=now,
            expires_at=min(
                session.expires_at,
                now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            ),
        )
    )
    return secret


def create(db, user, settings, *, strength="password", now=None, authenticated_at=None):
    now = now or utcnow()
    if not eligible(user):
        raise InvalidSession()
    session = BrowserSession(
        id=uuid4(),
        user_id=user.id,
        csrf_nonce=uuid4(),
        created_at=now,
        authenticated_at=authenticated_at or now,
        expires_at=now + timedelta(days=settings.SESSION_ABSOLUTE_DAYS),
        idle_expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        version=1,
        strength=strength,
    )
    db.add(session)
    db.flush()
    refresh = add_refresh(db, session, settings, now)
    return CredentialPair(access_token(session, settings, now), refresh, session.id)


def authenticate(db, token, settings, *, now=None):
    now = now or utcnow()
    try:
        claims = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=["HS256"],
            issuer=settings.AUTH_TOKEN_ISSUER,
            audience=settings.AUTH_TOKEN_AUDIENCE,
            options={
                "require": [
                    "sub",
                    "sid",
                    "ver",
                    "iss",
                    "aud",
                    "iat",
                    "exp",
                    "jti",
                    "typ",
                ]
            },
        )
        if claims["typ"] != "access":
            raise InvalidSession()
        session = db.get(BrowserSession, UUID(claims["sid"]))
        if (
            not active(session, now)
            or str(session.user_id) != claims["sub"]
            or session.version != claims["ver"]
        ):
            raise InvalidSession()
        user = db.get(User, session.user_id)
        if not eligible(user):
            raise InvalidSession()
        return user, session
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise InvalidSession() from None


def refresh_session(db, secret, *, now=None):
    now = now or utcnow()
    if not isinstance(secret, str) or len(secret) != 64:
        raise InvalidSession()
    credential = db.get(RefreshCredential, digest(secret))
    if not credential:
        raise InvalidSession()
    session = db.get(BrowserSession, credential.session_id)
    if (
        not active(session, now)
        or credential.expires_at <= now
        or not eligible(db.get(User, session.user_id))
    ):
        raise InvalidSession()
    return session, credential


def rotate(db, secret, settings, *, now=None):
    """Caller commits success OR replay revocation before returning failure.

    Every rotation locks the family first, then reloads the credential after the
    lock; concurrent requests cannot both consume the same token.
    """
    now = now or utcnow()
    if not isinstance(secret, str) or len(secret) != 64:
        raise InvalidSession()
    credential = db.get(RefreshCredential, digest(secret))
    if not credential:
        raise InvalidSession()
    session = db.get(BrowserSession, credential.session_id)
    if not session:
        raise InvalidSession()
    session = db.execute(
        select(BrowserSession)
        .where(BrowserSession.id == session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    credential = db.execute(
        select(RefreshCredential)
        .where(RefreshCredential.digest == digest(secret))
        .execution_options(populate_existing=True)
    ).scalar_one()
    if not active(session, now):
        raise InvalidSession()
    if credential.consumed_at is not None:
        session.revoked_at = now
        return None  # Commit revocation, then return unauthorized outside transaction.
    if credential.expires_at <= now or not eligible(db.get(User, session.user_id)):
        raise InvalidSession()
    credential.consumed_at = now
    session.idle_expires_at = min(
        session.expires_at, now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    refresh = add_refresh(db, session, settings, now)
    credential.successor_digest = digest(refresh)
    return CredentialPair(access_token(session, settings, now), refresh, session.id)


def revoke_user(db, user_id, *, now=None):
    from api.modules.mobile_auth.models import MobileSession

    db.flush()  # Persist security changes (and their revocation trigger) before new sessions.
    db.execute(
        update(BrowserSession)
        .where(BrowserSession.user_id == user_id, BrowserSession.revoked_at.is_(None))
        .values(revoked_at=now or utcnow())
    )
    db.execute(
        update(MobileSession)
        .where(MobileSession.user_id == user_id, MobileSession.revoked_at.is_(None))
        .values(revoked_at=now or utcnow())
    )


def cookie_names(settings):
    prefix = "__Host-" if settings.ENVIRONMENT == "production" else "mp_dev_"
    return {
        name: prefix + name for name in ("access", "refresh", "preauth", "oauth")
    } | {
        "guest": "__Host-guest"
        if settings.ENVIRONMENT == "production"
        else "anonymous_session"
    }


def set_cookies(response, pair, settings):
    names = cookie_names(settings)
    for kind, value, age in [
        ("access", pair.access, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60),
        ("refresh", pair.refresh, settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400),
    ]:
        response.set_cookie(
            names[kind],
            value,
            max_age=age,
            path="/",
            httponly=True,
            secure=settings.ENVIRONMENT == "production",
            samesite="lax",
        )
    response.headers["Cache-Control"] = "no-store, private"


def clear_cookies(response, settings, *, preserve_guest=False):
    names = cookie_names(settings)
    for name in names.values():
        if preserve_guest and name == names["guest"]:
            continue
        response.delete_cookie(
            name,
            path="/",
            secure=settings.ENVIRONMENT == "production",
            httponly=True,
            samesite="lax",
        )
    response.headers["Cache-Control"] = "no-store, private"
