"""One-use verification/reset links and reauthenticated security changes."""

from datetime import timedelta
import secrets
from fastapi import Depends, HTTPException, Request, Response
from .limiting import BrowserRateLimit as RateLimiter
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from api.v1.app.user.models.user_model import User
from api.v1.app.user.schemas.requests.user import (
    UserRegister,
    PasswordResetEmail,
    VerifyEmail,
    validate_password,
)
from api.v1.app.enums.enums import RoleType
from api.v1.utils.passwords import pwd_context
from api.v1.utils.config import settings
from api.v1.utils.email_sender import send_email
from api.v1.database.db import get_db
from .models import SecurityAction
from . import sessions
from .http import router, current_user, PRIVATE, user_payload

GENERIC = {
    "message": "Request received. If the address is eligible, check your email or request another link."
}


def action(db, user, purpose):
    token = secrets.token_urlsafe(32)
    db.add(
        SecurityAction(
            token_digest=sessions.digest(token),
            user_id=user.id,
            purpose=purpose,
            expires_at=sessions.utcnow() + timedelta(hours=1),
        )
    )
    return token


async def deliver(email, token, purpose):
    path = "verify-successful" if purpose == "verify" else "reset-password"
    action_url = f"{settings.FRONTEND_URL.rstrip('/')}/{path}?token={token}"
    if purpose == "verify":
        subject = "Welcome to MartsPlaza! Please verify your email address."
        body = (
            "Thanks for signing up with MartsPlaza.\n\n"
            "Before you can start exploring the best deals and offers, we just need to make sure "
            "this email belongs to you. Click the button below to verify your email address.\n\n"
            "If you didn't create an account with us, no worries—you can safely ignore this email."
        )
        cta_label = "Verify email address"
        footer_reason = (
            "You're receiving this email because you created an account on MartsPlaza."
        )
    else:
        subject = "Reset your MartsPlaza password"
        body = (
            "We received a request to reset the password for your MartsPlaza account.\n\n"
            "Click the button below to choose a new password. For your security, this link expires in 1 hour.\n\n"
            "If you didn't request a password reset, you can safely ignore this email—your current password will remain unchanged."
        )
        cta_label = "Reset your password"
        footer_reason = "You're receiving this email because a password reset was requested for your MartsPlaza account."
    delivered = await send_email(
        to_email=email,
        subject=subject,
        body=body,
        cta_url=action_url,
        cta_label=cta_label,
        footer_reason=footer_reason,
    )

    # Keep unknown/known-address responses indistinguishable on SMTP failure.
    # This acknowledges the request, never mailbox delivery. Resend issues a new link.
    if not delivered:
        from api.infrastructure.telemetry import diagnostic

        diagnostic("auth.email_failed")
    return delivered


def consume(db, token, purpose):
    row = db.get(SecurityAction, sessions.digest(token))
    if not row or row.purpose != purpose:
        raise HTTPException(400, "Invalid or expired link", headers=PRIVATE)
    user = db.execute(
        select(User).where(User.id == row.user_id).with_for_update()
    ).scalar_one()
    row = db.execute(
        select(SecurityAction)
        .where(SecurityAction.token_digest == sessions.digest(token))
        .execution_options(populate_existing=True)
    ).scalar_one()
    if (
        row.consumed_at
        or row.expires_at <= sessions.utcnow()
        or not user.is_active
        or user.deleted_at
    ):
        raise HTTPException(400, "Invalid or expired link", headers=PRIVATE)
    db.execute(
        update(SecurityAction)
        .where(
            SecurityAction.user_id == user.id,
            SecurityAction.purpose == purpose,
            SecurityAction.consumed_at.is_(None),
        )
        .values(consumed_at=sessions.utcnow())
    )
    return user


@router.post(
    "/register",
    status_code=201,
    dependencies=[Depends(RateLimiter(times=5, minutes=1))],
)
async def register(
    body: UserRegister, response: Response, db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    email = str(body.email).lower()
    if db.execute(select(User.id).where(User.email == email)).first():
        return GENERIC
    user = User(
        email=email,
        first_name=body.first_name,
        last_name=body.last_name,
        phone=body.phone,
        hashed_password=pwd_context.hash(body.password),
    )
    db.add(user)
    db.flush()
    token = action(db, user, "verify")
    db.commit()
    await deliver(email, token, "verify")
    return GENERIC


@router.post("/verify_email")
def verify(body: VerifyEmail, response: Response, db: Session = Depends(get_db)):
    user = consume(db, body.token, "verify")
    user.email_verified = True
    db.commit()
    response.headers.update(PRIVATE)
    return {"message": "Email verified. Sign in to continue.", "email_verified": True}


async def request_email(body, response, db, purpose):
    response.headers.update(PRIVATE)
    user = db.execute(
        select(User).where(User.email == str(body.email).lower())
    ).scalar_one_or_none()
    if (
        user
        and user.is_active
        and not user.deleted_at
        and (purpose != "verify" or not user.email_verified)
    ):
        token = action(db, user, purpose)
        db.commit()
        await deliver(user.email, token, purpose)
    return GENERIC


@router.post(
    "/resend_verification_email",
    dependencies=[Depends(RateLimiter(times=3, minutes=1))],
)
async def resend(
    body: PasswordResetEmail, response: Response, db: Session = Depends(get_db)
):
    return await request_email(body, response, db, "verify")


@router.post(
    "/forgot_password", dependencies=[Depends(RateLimiter(times=3, minutes=1))]
)
async def forgot(
    body: PasswordResetEmail, response: Response, db: Session = Depends(get_db)
):
    return await request_email(body, response, db, "reset")


class PasswordBody(BaseModel):
    token: str = ""
    current_password: str | None = None
    hashed_password: str = Field(min_length=8, max_length=128)
    confirm_password: str

    @model_validator(mode="after")
    def strong(self):
        validate_password(self.hashed_password)
        if self.hashed_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


@router.post("/reset_password")
def reset(body: PasswordBody, response: Response, db: Session = Depends(get_db)):
    user = consume(db, body.token, "reset")
    user.hashed_password = pwd_context.hash(body.hashed_password)
    sessions.revoke_user(db, user.id)
    db.commit()
    sessions.clear_cookies(response, settings, preserve_guest=True)
    return {
        "message": "Password reset. Verify your email before signing in."
        if not user.email_verified
        else "Password reset. Sign in again.",
        "email_verification_required": not user.email_verified,
    }


def recent(request):
    session = request.state.browser_session
    if session.authenticated_at < sessions.utcnow() - timedelta(
        minutes=5
    ) or session.strength not in {"password", "google"}:
        raise HTTPException(
            401, "Sign in again before changing account security", headers=PRIVATE
        )


class RoleBody(BaseModel):
    role: RoleType


@router.post("/role/select")
def select_role(
    body: RoleBody,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    if user.role != RoleType.UNSET or body.role not in {
        RoleType.BUYER,
        RoleType.MERCHANT,
    }:
        raise HTTPException(409, "Role has already been selected", headers=PRIVATE)
    return change_role(db, user, body.role, response, request.state.browser_session)


def change_role(db, user, role, response, previous):
    user.role = role
    sessions.revoke_user(db, user.id)
    from api.modules.mobile_auth.models import MobileSession

    if isinstance(previous, MobileSession):
        from api.modules.mobile_auth.http import create_session

        result = create_session(
            db,
            user,
            device_id=previous.device_id,
            platform=previous.platform,
            authenticated_at=previous.authenticated_at,
        )
        db.commit()
        response.headers.update(PRIVATE)
        return {"message": "Role updated", **result}
    pair = sessions.create(
        db,
        user,
        settings,
        strength=previous.strength,
        authenticated_at=previous.authenticated_at,
    )
    payload = user_payload(user, db)
    db.commit()
    sessions.set_cookies(response, pair, settings)
    return {"message": "Role updated", "user_data": payload}


@router.post("/role/upgrade")
def upgrade(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    if user.role != RoleType.BUYER:
        raise HTTPException(409, "Buyer account required", headers=PRIVATE)
    return change_role(
        db, user, RoleType.MERCHANT, response, request.state.browser_session
    )


@router.post("/password/setup")
def password_change(
    body: PasswordBody,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    if user.hashed_password:
        if not body.current_password or not pwd_context.verify(
            body.current_password, user.hashed_password
        ):
            raise HTTPException(401, "Current password required", headers=PRIVATE)
    elif request.state.browser_session.strength != "google":
        raise HTTPException(401, "Verified social sign-in required", headers=PRIVATE)
    user.hashed_password = pwd_context.hash(body.hashed_password)
    sessions.revoke_user(db, user.id)
    db.commit()
    sessions.clear_cookies(response, settings, preserve_guest=True)
    return {"message": "Password updated. Sign in again."}
