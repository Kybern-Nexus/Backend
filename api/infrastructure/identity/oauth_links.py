"""Explicit Google linking: verified provider identity plus independent password."""

import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, EmailStr, SecretStr, StrictBool
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.v1.app.user.models.anonymous_user import GUEST_COOKIE
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

from . import csrf, sessions
from .guests import claim_for_sign_in
from .http import _DUMMY_HASH, PRIVATE, check_csrf, login_limiter, router
from .models import OAuthIdentity, OAuthLinkIntent


def cookie():
    return (
        "__Host-" if settings.ENVIRONMENT == "production" else "mp_dev_"
    ) + "google_link"


def clear(response):
    response.delete_cookie(
        cookie(),
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )


def prepare(db, request, user, subject):
    # A Google assertion alone must never activate an existing local password.
    response = RedirectResponse(
        settings.FRONTEND_URL.rstrip("/") + "/login?error=account_link_required",
        status_code=303,
        headers={**PRIVATE, "X-Auth-Error": "account_link_required"},
    )
    clear(response)
    if not sessions.eligible(user) or not user.hashed_password:
        return response
    if db.scalar(select(OAuthIdentity).where(OAuthIdentity.user_id == user.id)):
        return response
    browser = request.cookies.get(sessions.cookie_names(settings)["oauth"], "")
    token = secrets.token_urlsafe(32)
    now = sessions.utcnow()
    # Retire unused challenges; retain consumed challenges as linking audit proof.
    db.execute(
        delete(OAuthLinkIntent).where(
            OAuthLinkIntent.consumed_at.is_(None),
            (OAuthLinkIntent.expires_at <= now)
            | (
                (OAuthLinkIntent.user_id == user.id)
                & (OAuthLinkIntent.browser_digest == sessions.digest(browser))
            ),
        )
    )
    db.add(
        OAuthLinkIntent(
            token_digest=sessions.digest(token),
            browser_digest=sessions.digest(browser),
            user_id=user.id,
            subject=subject,
            email=user.email,
            expires_at=now + timedelta(minutes=10),
        )
    )
    db.commit()
    response.set_cookie(
        cookie(),
        token,
        max_age=600,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    return response


def pending(db, request):
    token = request.cookies.get(cookie(), "")
    browser = request.cookies.get(sessions.cookie_names(settings)["oauth"], "")
    if not token or not browser or len(token) > 128 or len(browser) > 128:
        return None
    row = db.get(OAuthLinkIntent, sessions.digest(token))
    if not row or row.consumed_at or row.expires_at <= sessions.utcnow():
        return None
    return (
        row
        if hmac.compare_digest(row.browser_digest, sessions.digest(browser))
        else None
    )


@router.get("/google/link/pending")
def status(
    request: Request, response: Response, db: Annotated[Session, Depends(get_db)]
):
    response.headers.update(PRIVATE)
    row = pending(db, request)
    user = db.get(User, row.user_id) if row else None
    if not row or not sessions.eligible(user) or user.email != row.email:
        return {"pending": False}
    return {
        "pending": True,
        "email": user.email,
        "expires_at": row.expires_at.isoformat(),
    }


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr
    acknowledged: StrictBool


@router.post("/google/link/complete", dependencies=[Depends(login_limiter)])
def complete(
    body: Confirmation,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    check_csrf(request, db)
    response.headers.update(PRIVATE)
    row = pending(db, request)
    if not row or body.acknowledged is not True or str(body.email).lower() != row.email:
        raise HTTPException(
            409, "Restart Google sign-in to connect your account", headers=PRIVATE
        )
    # User-first lock ordering matches password reset and normal login.
    user = db.scalar(select(User).where(User.id == row.user_id).with_for_update())
    row = db.scalar(
        select(OAuthLinkIntent)
        .where(OAuthLinkIntent.token_digest == row.token_digest)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not row or row.consumed_at or row.expires_at <= sessions.utcnow():
        raise HTTPException(
            409, "Restart Google sign-in to connect your account", headers=PRIVATE
        )
    try:
        valid = pwd_context.verify(
            body.password.get_secret_value(),
            user.hashed_password if user and user.hashed_password else _DUMMY_HASH,
        )
    except (ValueError, TypeError):
        valid = False
    if not valid or not sessions.eligible(user) or user.email != row.email:
        raise HTTPException(401, "Password confirmation failed", headers=PRIVATE)
    previous = csrf.session_from_cookies(db, request.cookies, settings)
    if previous and previous.user_id != user.id:
        raise HTTPException(
            409, "Sign out before connecting a different account", headers=PRIVATE
        )
    try:
        db.add(OAuthIdentity(subject=row.subject, user_id=user.id))
        db.flush()
        claim_for_sign_in(db, request.cookies.get(GUEST_COOKIE), user.id)
        if previous:
            previous.revoked_at = sessions.utcnow()
        pair = sessions.create(db, user, settings, strength="password")
        row.consumed_at = sessions.utcnow()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "This account already has a Google connection", headers=PRIVATE
        ) from None
    from api.infrastructure.telemetry import diagnostic

    diagnostic("auth.google_link_completed")
    sessions.set_cookies(response, pair, settings)
    clear(response)
    response.delete_cookie(
        sessions.cookie_names(settings)["oauth"],
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    response.delete_cookie(
        GUEST_COOKIE,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    return {"connected": True}


@router.post("/google/link/cancel")
def cancel(
    request: Request, response: Response, db: Annotated[Session, Depends(get_db)]
):
    check_csrf(request, db)
    row = pending(db, request)
    if row:
        db.execute(
            delete(OAuthLinkIntent).where(
                OAuthLinkIntent.token_digest == row.token_digest,
                OAuthLinkIntent.consumed_at.is_(None),
            )
        )
        db.commit()
    clear(response)
    response.headers.update(PRIVATE)
    return {"cancelled": True}
