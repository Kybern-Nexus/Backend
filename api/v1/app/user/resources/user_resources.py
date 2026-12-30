#!/usr/bin/python3

from api.v1.utils.logger import logger
from fastapi import APIRouter, HTTPException, status
from typing import Any
from api.v1.app.user.managers.user_manager import UserManager
from api.v1.app.user.schemas.requests.user import UpdateUser
from fastapi import Depends
from api.v1.utils.auth import get_current_user
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
router = APIRouter(prefix="/api/v1/user", tags=["User Related Endpoints"])


@router.get("/me")
async def get_user_profile(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Fetch current authenticated user details."""
    return await UserManager.get_user_profile(current_user.id, db)


@router.patch(
    "/update", status_code=status.HTTP_200_OK, summary="Update user profile"
)
async def update_user_profile(
    user_data: UpdateUser,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    try:
        result = await UserManager.get_and_update_user(current_user.id, user_data.model_dump(), db)
        return result
    except ValueError as e:
        logger.error(f"Error updating user profile: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Request could not be completed")
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Request could not be completed"
        )


from api.infrastructure.identity.recovery import password_change, PasswordBody
from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field
import hashlib
import hmac
import json
import secrets
from fastapi_limiter import FastAPILimiter
from api.v1.app.user.models.user_model import User
from api.v1.utils.email_sender import send_email
from api.infrastructure.identity.http import PRIVATE, check_csrf


class PhoneOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=7, max_length=24)


class PhoneOtpVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=7, max_length=24)
    code: str = Field(pattern=r"^\d{6}$")


def _normalize_ng_phone(user: User, raw_phone: str) -> str:
    from api.infrastructure.payluk_customers import CustomerProfile

    try:
        return CustomerProfile(
            user.first_name or "User",
            user.last_name or "Account",
            user.email,
            raw_phone.strip(),
        ).phone
    except ValueError:
        raise HTTPException(
            status_code=422, detail="Enter a valid Nigerian phone number."
        ) from None


def _phone_variants(normalized: str) -> list[str]:
    if normalized.startswith("0") and len(normalized) == 11:
        return [normalized, "+234" + normalized[1:], "234" + normalized[1:]]
    return [normalized]


@router.post("/phone/request-otp")
async def request_phone_otp(
    body: PhoneOtpRequest,
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a 6-digit verification code to the user's email before updating their phone."""
    check_csrf(request, db)
    user = db.get(User, current_user.id)
    if not user or user.deleted_at:
        raise HTTPException(status_code=404, detail="User not found.")
    normalized = _normalize_ng_phone(user, body.phone)
    duplicate = (
        db.query(User.id)
        .filter(
            User.phone.in_(_phone_variants(normalized)),
            User.id != user.id,
            User.deleted_at.is_(None),
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="This phone number is already linked to another account.",
        )
    redis = FastAPILimiter.redis
    if redis is None:
        raise HTTPException(
            status_code=503, detail="Verification service temporarily unavailable."
        )
    code = f"{secrets.randbelow(1_000_000):06d}"
    payload = json.dumps(
        {
            "phone": normalized,
            "code_hash": hashlib.sha256(code.encode()).hexdigest(),
            "attempts": 0,
        }
    )
    await redis.set(f"phone_otp:{user.id}", payload, ex=600)
    await send_email(
        user.email,
        "Your MartsPlaza phone verification code",
        (
            f"Hi {user.first_name or 'there'},\n\n"
            f"Use verification code {code} to confirm updating your MartsPlaza phone number to {normalized}.\n"
            "This code expires in 10 minutes. If you did not request this change, ignore this email."
        ),
        footer_reason="You received this email because a phone number update was requested on your MartsPlaza account.",
    )
    response.headers.update(PRIVATE)
    return {
        "message": "Verification code sent to your account email.",
        "phone": normalized,
        "expires_in_seconds": 600,
    }


@router.post("/phone/verify-otp")
async def verify_phone_otp(
    body: PhoneOtpVerify,
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Verify the 6-digit code and persist the user's new Nigerian phone number."""
    check_csrf(request, db)
    user = db.get(User, current_user.id)
    if not user or user.deleted_at:
        raise HTTPException(status_code=404, detail="User not found.")
    normalized = _normalize_ng_phone(user, body.phone)
    redis = FastAPILimiter.redis
    if redis is None:
        raise HTTPException(
            status_code=503, detail="Verification service temporarily unavailable."
        )
    key = f"phone_otp:{user.id}"
    raw = await redis.get(key)
    if not raw:
        raise HTTPException(
            status_code=400, detail="Verification code expired. Request a new code."
        )
    record = json.loads(raw)
    attempts = int(record.get("attempts", 0))
    if attempts >= 5:
        await redis.delete(key)
        raise HTTPException(
            status_code=429,
            detail="Too many incorrect attempts. Request a new verification code.",
        )
    expected_hash = str(record.get("code_hash", ""))
    provided_hash = hashlib.sha256(body.code.encode()).hexdigest()
    if record.get("phone") != normalized or not hmac.compare_digest(
        expected_hash, provided_hash
    ):
        record["attempts"] = attempts + 1
        await redis.set(key, json.dumps(record), ex=600)
        raise HTTPException(
            status_code=400, detail="Invalid verification code. Please check and retry."
        )
    duplicate = (
        db.query(User.id)
        .filter(
            User.phone.in_(_phone_variants(normalized)),
            User.id != user.id,
            User.deleted_at.is_(None),
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="This phone number is already linked to another account.",
        )
    user.phone = normalized
    db.commit()
    await redis.delete(key)
    response.headers.update(PRIVATE)
    return {
        "message": "Phone number verified and updated.",
        "phone": normalized,
    }


@router.patch("/password/change")
def update_user_password(body: PasswordBody, request: Request, response: Response,
    user=Depends(get_current_user), db: Session=Depends(get_db)):
    return password_change(body,request,response,user,db)


class DeleteAccountBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=6, max_length=6)
    password: str | None = Field(default=None, max_length=128)


@router.post("/delete-account")
def delete_own_account(
    body: DeleteAccountBody,
    request: Request,
    response: Response,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Automated clean account deletion (A16): verifies zero active obligations before anonymizing."""
    from sqlalchemy import or_, select
    from api.infrastructure.identity import sessions
    from api.infrastructure.jobs.models import utcnow
    from api.modules.commerce.after_sales_models import RefundOperation
    from api.modules.commerce.dispute_models import DisputeCase
    from api.modules.commerce.orchestration_models import FinanceCase
    from api.modules.commerce.order_models import CheckoutOrder
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.user.managers.auth_manager import pwd_context

    check_csrf(request, db)
    if body.confirmation.strip().upper() != "DELETE":
        raise HTTPException(
            status_code=422, detail='Type "DELETE" to confirm account deletion.'
        )
    user = db.get(User, current_user.id)
    if not user or user.deleted_at:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.hashed_password:
        if not body.password or not pwd_context.verify(
            body.password, user.hashed_password
        ):
            raise HTTPException(
                status_code=403,
                detail="Enter your current password to confirm account deletion.",
            )

    store_ids = list(
        db.scalars(
            select(Store.id).where(Store.owner_id == user.id, Store.deleted_at.is_(None))
        )
    )
    open_orders = (
        db.query(CheckoutOrder.id)
        .filter(
            or_(
                CheckoutOrder.buyer_id == user.id,
                CheckoutOrder.store_id.in_(store_ids) if store_ids else False,
            ),
            CheckoutOrder.status.in_(["payment_pending", "refund_required"]),
        )
        .count()
    )
    now = utcnow()
    from api.modules.commerce import disputes as commerce_disputes

    user_disputes = list(
        db.scalars(
            select(DisputeCase)
            .join(CheckoutOrder, CheckoutOrder.id == DisputeCase.order_id)
            .filter(
                or_(
                    CheckoutOrder.buyer_id == user.id,
                    CheckoutOrder.store_id.in_(store_ids) if store_ids else False,
                )
            )
        )
    )
    open_disputes = sum(
        1
        for case in user_disputes
        if commerce_disputes.state(db, case, now)
        not in {"resolved", "closed", "resolution_agreed"}
    )
    pending_holds = (
        db.query(FinanceCase.id)
        .filter(
            FinanceCase.store_id.in_(store_ids),
            FinanceCase.financial_hold.is_(True),
        )
        .count()
        if store_ids
        else 0
    )
    owed_refunds = (
        db.query(RefundOperation.id)
        .join(CheckoutOrder, CheckoutOrder.id == RefundOperation.order_id)
        .filter(
            or_(
                CheckoutOrder.buyer_id == user.id,
                CheckoutOrder.store_id.in_(store_ids) if store_ids else False,
            ),
            RefundOperation.bank_paid_at.is_(None),
            RefundOperation.state.notin_(["completed", "cancelled", "rejected"]),
        )
        .count()
    )
    blockers = {
        "open_orders": open_orders,
        "open_disputes": open_disputes,
        "pending_holds": pending_holds,
        "owed_refunds": owed_refunds,
    }
    if any(v > 0 for v in blockers.values()):
        raise HTTPException(
            status_code=409,
            detail="Your account has active orders, disputes, or pending financial obligations that must settle before deletion.",
            headers=PRIVATE,
        )

    now = utcnow()
    user.deleted_at = now
    user.is_active = False
    user.first_name = "Deleted"
    user.last_name = "User"
    user.phone = None
    user.photo_url = None
    user.hashed_password = None
    user.email = f"deleted-{user.id}@deleted.martsplaza.local"
    if store_ids:
        for store in db.scalars(select(Store).where(Store.id.in_(store_ids))):
            store.deleted_at = now
            store.accepting_orders = False
    sessions.revoke_user(db, user.id, now=now)
    db.commit()
    from api.v1.utils.config import settings

    sessions.clear_cookies(response, settings)
    response.headers.update(PRIVATE)
    return {
        "deleted": True,
        "message": "Your MartsPlaza account has been deleted.",
    }
