"""Additive Bearer-token auth endpoints for native mobile clients."""

from datetime import timedelta
import hashlib
import secrets
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.identity import sessions
from api.infrastructure.identity.http import (
    PRIVATE,
    _DUMMY_HASH,
    current_user,
    login_limiter,
    user_payload,
)
from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

from api.infrastructure.identity.limiting import BrowserRateLimit
from api.v1.app.user.schemas.requests.user import (
    UserRegister,
    PasswordResetEmail,
    VerifyEmail,
    validate_password,
)
from .models import MobileRefreshCredential, MobileSession

refresh_limiter = BrowserRateLimit(times=30, identity_field="refresh_token")

router = APIRouter(prefix="/api/v1/mobile/auth", tags=["Mobile Auth"])


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _issue_access_token(session: MobileSession, now) -> str:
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
            "typ": "mobile_access",
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm="HS256",
    )


def _issue_refresh_token(db: Session, session: MobileSession, now) -> str:
    raw = secrets.token_urlsafe(48)
    db.add(
        MobileRefreshCredential(
            digest=_digest(raw),
            session_id=session.id,
            created_at=now,
            expires_at=min(
                session.expires_at,
                now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            ),
        )
    )
    return raw


def authenticate_mobile_bearer(
    db: Session, token: str, app_settings
) -> tuple[User, MobileSession]:
    now = utcnow()
    try:
        claims = jwt.decode(
            token,
            app_settings.SECRET_KEY.get_secret_value(),
            algorithms=["HS256"],
            issuer=app_settings.AUTH_TOKEN_ISSUER,
            audience=app_settings.AUTH_TOKEN_AUDIENCE,
            options={
                "require": ["sub", "sid", "ver", "exp", "iat", "iss", "aud", "typ"]
            },
        )
        if claims.get("typ") != "mobile_access":
            raise sessions.InvalidSession()
        user_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
        version = int(claims["ver"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise sessions.InvalidSession() from None

    session = db.get(MobileSession, session_id)
    if (
        not session
        or session.user_id != user_id
        or session.version != version
        or not sessions.active(session, now)
    ):
        raise sessions.InvalidSession()
    user = db.get(User, user_id)
    if not sessions.eligible(user):
        raise sessions.InvalidSession()
    return user, session


class MobileLoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    device_id: str = Field(default="unknown", min_length=1, max_length=128)
    platform: str = Field(default="unknown", pattern=r"^(ios|android|unknown)$")


class MobileRefreshBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    refresh_token: str = Field(min_length=16, max_length=512)


@router.post("/login", dependencies=[Depends(login_limiter)])
def mobile_login(
    body: MobileLoginBody,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.execute(
        select(User).where(User.email == str(body.email).lower()).with_for_update()
    ).scalar_one_or_none()
    try:
        valid = pwd_context.verify(
            body.password,
            user.hashed_password if user and user.hashed_password else _DUMMY_HASH,
        )
    except (ValueError, TypeError):
        valid = False
    if (
        valid
        and user
        and user.is_active
        and user.deleted_at is None
        and not user.email_verified
    ):
        raise HTTPException(
            403,
            "Verify your email before signing in",
            headers={**PRIVATE, "X-Auth-Error": "email_verification_required"},
        )
    if not valid or not sessions.eligible(user):
        raise HTTPException(401, "Invalid email or password", headers=PRIVATE)

    result = create_session(db, user, device_id=body.device_id, platform=body.platform)
    db.commit()
    response.headers.update(PRIVATE)
    return result


def create_session(db, user, *, device_id, platform, authenticated_at=None):
    """Issue native credentials after serializing with account security changes."""
    now = utcnow()
    session = MobileSession(
        id=uuid4(),
        user_id=user.id,
        device_id=device_id,
        platform=platform,
        created_at=now,
        authenticated_at=authenticated_at or now,
        expires_at=now + timedelta(days=settings.SESSION_ABSOLUTE_DAYS),
        idle_expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        version=1,
    )
    db.add(session)
    db.flush()
    refresh_token = _issue_refresh_token(db, session, now)
    access_token = _issue_access_token(session, now)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user_data": user_payload(user, db),
    }


@router.post("/refresh", dependencies=[Depends(refresh_limiter)])
def mobile_refresh(
    body: MobileRefreshBody,
    response: Response,
    db: Session = Depends(get_db),
):
    now = utcnow()
    cred = db.scalar(
        select(MobileRefreshCredential)
        .where(MobileRefreshCredential.digest == _digest(body.refresh_token))
        .with_for_update()
    )
    if not cred:
        raise HTTPException(401, "Invalid refresh token", headers=PRIVATE)
    session = db.scalar(
        select(MobileSession)
        .where(MobileSession.id == cred.session_id)
        .with_for_update()
    )
    if cred.consumed_at is not None:
        if session and session.revoked_at is None:
            session.revoked_at = now
            db.commit()
        raise HTTPException(401, "Refresh token already used", headers=PRIVATE)
    if not session or not sessions.active(session, now) or cred.expires_at <= now:
        raise HTTPException(401, "Refresh token expired", headers=PRIVATE)
    user = db.get(User, session.user_id)
    if not sessions.eligible(user):
        raise HTTPException(401, "Account unavailable", headers=PRIVATE)

    new_refresh = _issue_refresh_token(db, session, now)
    cred.consumed_at = now
    cred.successor_digest = _digest(new_refresh)
    session.idle_expires_at = min(
        session.expires_at, now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    access_token = _issue_access_token(session, now)
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "access_token": access_token,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user_data": user_payload(user, db),
    }


@router.get("/session")
def mobile_session_info(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = request.state.browser_session
    response.headers.update(PRIVATE)
    return {"user_data": user_payload(user, db), "session_id": str(session.id)}


@router.post("/logout")
def mobile_logout(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = request.state.browser_session
    if isinstance(session, MobileSession) and session.revoked_at is None:
        session.revoked_at = utcnow()
        db.commit()
    response.headers.update(PRIVATE)
    return {"logged_out": True}


# Reuse the current one-use SecurityAction recovery flow. Links can be opened
# in the browser or consumed by the app; legacy signed links are not introduced.
@router.post("/register", status_code=201, dependencies=[Depends(BrowserRateLimit())])
async def mobile_register(
    body: UserRegister,
    response: Response,
    db: Session = Depends(get_db),
):
    from api.infrastructure.identity import recovery

    return await recovery.register(body, response, db)


@router.post("/resend-verification", dependencies=[Depends(BrowserRateLimit(times=3))])
async def mobile_resend_verification(
    body: PasswordResetEmail,
    response: Response,
    db: Session = Depends(get_db),
):
    from api.infrastructure.identity import recovery

    return await recovery.resend(body, response, db)


@router.post("/verify-email")
def mobile_verify_email(
    body: VerifyEmail,
    response: Response,
    db: Session = Depends(get_db),
):
    from api.infrastructure.identity import recovery

    return recovery.verify(body, response, db)


@router.post("/forgot-password", dependencies=[Depends(BrowserRateLimit(times=3))])
async def mobile_forgot_password(
    body: PasswordResetEmail,
    response: Response,
    db: Session = Depends(get_db),
):
    from api.infrastructure.identity import recovery

    return await recovery.forgot(body, response, db)


class MobileResetBody(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    hashed_password: str = Field(min_length=8, max_length=128)
    # Current native client submits one password field; accept confirmation
    # when supplied, and always enforce the same strength policy as the web.
    confirm_password: str | None = None

    @model_validator(mode="after")
    def strong(self):
        validate_password(self.hashed_password)
        if (
            self.confirm_password is not None
            and self.hashed_password != self.confirm_password
        ):
            raise ValueError("Passwords do not match")
        return self


@router.post("/reset-password")
def mobile_reset_password(
    body: MobileResetBody,
    response: Response,
    db: Session = Depends(get_db),
):
    from api.infrastructure.identity import recovery

    payload = recovery.PasswordBody(
        token=body.token,
        hashed_password=body.hashed_password,
        confirm_password=body.hashed_password,
    )
    result = recovery.reset(payload, Response(), db)
    response.headers.update(PRIVATE)
    return result


class MobileGoogleAuthBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_token: str | None = Field(default=None, max_length=4096)
    access_token: str | None = Field(default=None, max_length=4096)
    device_id: str | None = Field(default=None, max_length=128)
    platform: str = Field(default="unknown", max_length=32)


@router.post("/google", dependencies=[Depends(login_limiter)])
async def mobile_google_login(
    body: MobileGoogleAuthBody,
    response: Response,
    db: Session = Depends(get_db),
):
    import httpx
    from api.v1.app.enums.enums import AuthProvider

    response.headers.update(PRIVATE)
    if not body.id_token and not body.access_token:
        raise HTTPException(400, "Provide a Google id_token or access_token")

    profile: dict | None = None
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            if body.id_token:
                res = await client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": body.id_token},
                )
            else:
                res = await client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {body.access_token}"},
                )
        if res.status_code != 200:
            raise HTTPException(401, "Invalid or expired Google credential")
        profile = res.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Unable to verify Google sign-in right now") from None

    email = str(profile.get("email") or "").strip().lower()
    email_verified = str(profile.get("email_verified") or "").lower() in {"true", "1"}
    if not email or not email_verified:
        raise HTTPException(401, "Google account email is not verified")

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        first_name = str(profile.get("given_name") or email.split("@")[0])[:50]
        last_name = str(profile.get("family_name") or "User")[:50]
        user = User(
            first_name=first_name or "User",
            last_name=last_name or "User",
            email=email,
            hashed_password=pwd_context.hash(secrets.token_urlsafe(32)),
            photo_url=str(profile.get("picture") or "")[:500] or None,
            email_verified=True,
            auth_provider=AuthProvider.GOOGLE,
            is_active=True,
        )
        db.add(user)
        db.flush()
    else:
        if user.deleted_at is not None or not user.is_active:
            raise HTTPException(403, "Account is not active")
        if not user.email_verified:
            user.email_verified = True
        if not user.photo_url and profile.get("picture"):
            user.photo_url = str(profile["picture"])[:500]

    now = utcnow()
    session = MobileSession(
        id=uuid4(),
        user_id=user.id,
        device_id=(body.device_id or "mobile")[:128],
        platform=(body.platform or "unknown")[:32],
        version=1,
        created_at=now,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(session)
    db.flush()
    access_token = _issue_access_token(session, now)
    refresh_token = _issue_refresh_token(db, session, now)
    db.commit()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user_data": user_payload(user),
    }
