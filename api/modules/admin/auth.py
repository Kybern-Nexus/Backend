"""Dedicated authentication, session, CSRF, and MFA endpoints for AdminUser."""

import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pwdlib.exceptions import UnknownHashError
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.infrastructure.identity import csrf as identity_csrf
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.modules.support import access
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

from .models import AdminSession, AdminUser

login_limiter = BrowserRateLimit(times=5)

router = APIRouter(prefix="/api/v1/admin/auth", tags=["Admin Auth"])
PRIVATE = {"Cache-Control": "no-store, private", "Vary": "Cookie, Origin"}
_DUMMY_HASH = pwd_context.hash("AdminNonAccountTimingPassword!123")


def admin_cookie_name() -> str:
    return (
        "__Host-admin_session"
        if settings.ENVIRONMENT == "production"
        else "mp_dev_admin_session"
    )


def _token_digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _session_csrf(session: AdminSession) -> str:
    msg = f"admin-csrf:{session.id}:{session.csrf_nonce}".encode()
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        msg,
        hashlib.sha256,
    ).hexdigest()


def _authenticate(
    db: Session, raw_cookie: str | None
) -> tuple[AdminUser, AdminSession]:
    if not raw_cookie:
        raise HTTPException(401, "Admin authentication required", headers=PRIVATE)
    now = utcnow()
    session = db.scalar(
        select(AdminSession).where(
            AdminSession.token_digest == _token_digest(raw_cookie)
        )
    )
    if (
        not session
        or session.revoked_at is not None
        or session.expires_at <= now
        or session.idle_expires_at <= now
    ):
        raise HTTPException(401, "Admin authentication required", headers=PRIVATE)
    admin = db.get(AdminUser, session.admin_user_id)
    if not admin or not admin.is_active or admin.deleted_at:
        raise HTTPException(401, "Admin authentication required", headers=PRIVATE)
    if admin.marketplace_user_id is None:
        # Marketplace registration may happen after staff provisioning. This
        # association only restricts personal-case access; it grants no authority.
        admin.marketplace_user_id = db.scalar(
            select(User.id).where(User.email == admin.email)
        )
    session.idle_expires_at = now + timedelta(hours=8)
    db.flush()
    return admin, session


def check_admin_csrf(request: Request, db: Session | None = None) -> None:
    if not identity_csrf.origin_allowed(request.headers, settings):
        raise HTTPException(403, "Invalid request origin", headers=PRIVATE)
    session = getattr(request.state, "browser_session", None)
    token = request.headers.get("x-csrf-token")
    if (
        session is None
        or not token
        or not hmac.compare_digest(token, _session_csrf(session))
    ):
        raise HTTPException(403, "Invalid request verification", headers=PRIVATE)


def validate_admin_csrf(
    db: Session, cookies, headers, *, allow_anonymous=False
) -> None:
    if not identity_csrf.origin_allowed(headers, settings):
        raise identity_csrf.InvalidCSRF()
    try:
        _, session = _authenticate(db, cookies.get(admin_cookie_name()))
    except HTTPException:
        if allow_anonymous:
            identity_csrf.validate(db, cookies, headers, settings)
            return
        raise identity_csrf.InvalidCSRF() from None
    token = headers.get("x-csrf-token")
    if not token or not hmac.compare_digest(token, _session_csrf(session)):
        raise identity_csrf.InvalidCSRF()


def _current_admin(request: Request, db: Session) -> AdminUser:
    try:
        admin, session = _authenticate(db, request.cookies.get(admin_cookie_name()))
        request.state.browser_session = session
        request.state.admin_user = admin
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_admin_csrf(request, db)
        return admin
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(
            503, "Admin authentication temporarily unavailable", headers=PRIVATE
        ) from None


async def current_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    return await run_in_threadpool(_current_admin, request, db)


class AdminLoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MfaVerifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.get("/csrf")
def admin_csrf(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(admin_cookie_name())
    if raw:
        try:
            _, session = _authenticate(db, raw)
            response.headers.update(PRIVATE)
            return {"csrf_token": _session_csrf(session)}
        except HTTPException:
            pass
    token = identity_csrf.bootstrap(db, request.cookies, response, settings)
    response.headers.update(PRIVATE)
    return {"csrf_token": token}


@router.post("/login", dependencies=[Depends(login_limiter)])
def admin_login(
    body: AdminLoginBody,
    request: Request,
    db: Session = Depends(get_db),
):
    raw = request.cookies.get(admin_cookie_name())
    existing_session = None
    if raw:
        try:
            _, existing_session = _authenticate(db, raw)
        except HTTPException:
            existing_session = None
    if existing_session is not None:
        request.state.browser_session = existing_session
        check_admin_csrf(request, db)
    else:
        try:
            identity_csrf.validate(db, request.cookies, request.headers, settings)
        except identity_csrf.InvalidCSRF:
            raise HTTPException(
                403, "Invalid request verification", headers=PRIVATE
            ) from None
    admin = db.scalar(
        select(AdminUser).where(AdminUser.email == body.email.strip().lower())
    )
    hashed = admin.password_hash if admin else _DUMMY_HASH
    try:
        valid = pwd_context.verify(body.password, hashed)
    except (UnknownHashError, ValueError, TypeError):
        pwd_context.verify(body.password, _DUMMY_HASH)
        valid = False
    if not admin or not admin.is_active or admin.deleted_at or not valid:
        raise HTTPException(401, "Invalid admin credentials", headers=PRIVATE)

    now = utcnow()
    if existing_session is not None:
        existing_session.revoked_at = now
    raw_token = secrets.token_urlsafe(48)
    session = AdminSession(
        id=uuid4(),
        admin_user_id=admin.id,
        token_digest=_token_digest(raw_token),
        csrf_nonce=uuid4(),
        created_at=now,
        expires_at=now + timedelta(days=7),
        idle_expires_at=now + timedelta(hours=8),
    )
    db.add(session)
    db.commit()

    resp = JSONResponse(
        {
            "user": {
                "id": str(admin.id),
                "email": admin.email,
                "first_name": admin.first_name,
                "last_name": admin.last_name,
                "role": admin.role,
                "has_store": False,
            },
            "csrf_token": _session_csrf(session),
        },
        headers=PRIVATE,
    )
    resp.set_cookie(
        admin_cookie_name(),
        raw_token,
        max_age=7 * 86400,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    return resp


@router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
    admin: AdminUser = Depends(current_admin),
    db: Session = Depends(get_db),
):
    session: AdminSession = request.state.browser_session
    session.revoked_at = utcnow()
    db.commit()
    response.delete_cookie(
        admin_cookie_name(),
        path="/",
        secure=settings.ENVIRONMENT == "production",
        httponly=True,
        samesite="lax",
    )
    response.headers.update(PRIVATE)
    return {"logged_out": True}


@router.get("/session")
def admin_session_status(
    request: Request,
    response: Response,
    admin: AdminUser = Depends(current_admin),
    db: Session = Depends(get_db),
):
    session: AdminSession = request.state.browser_session
    grant = access.member(db, admin, session)
    try:
        access.require(db, admin, session, grant.permissions[0])
        verified = True
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        verified = False
    elevation = db.get(access.StaffElevation, session.id)
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "user_id": str(admin.id),
        "mfa_expires_at": elevation.expires_at if verified and elevation else None,
        "user": {
            "id": str(admin.id),
            "email": admin.email,
            "first_name": admin.first_name,
            "last_name": admin.last_name,
            "role": admin.role,
            "has_store": False,
        },
        "staff_name": f"{admin.first_name} {admin.last_name}".strip(),
        "state": grant.state,
        "permissions": grant.permissions,
        "mfa_verified": verified,
    }


@router.post("/mfa/enroll")
def admin_mfa_enroll(
    request: Request,
    response: Response,
    admin: AdminUser = Depends(current_admin),
    db: Session = Depends(get_db),
):
    secret = access.begin_enrollment(db, admin, request.state.browser_session)
    db.commit()
    response.headers.update(PRIVATE)
    label = quote("MartsPlaza admin:" + admin.email, safe="")
    return {
        "secret": secret,
        "authenticator_uri": f"otpauth://totp/{label}?secret={secret}&issuer=MartsPlaza&algorithm=SHA1&digits=6&period=30",
        "expires_in_seconds": 300,
    }


@router.post("/mfa/verify")
def admin_mfa_verify(
    body: MfaVerifyBody,
    request: Request,
    response: Response,
    admin: AdminUser = Depends(current_admin),
    db: Session = Depends(get_db),
):
    verified = access.verify(db, admin, request.state.browser_session, body.code)
    db.commit()
    if not verified:
        raise HTTPException(
            403, "Invalid or already used verification code", headers=PRIVATE
        )
    response.headers.update(PRIVATE)
    return {"mfa_verified": True}
