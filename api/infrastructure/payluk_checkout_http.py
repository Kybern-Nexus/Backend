"""Authenticated shared Payluk checkout with explicit profile-sharing consent."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.infrastructure import payluk_budget as budget
from api.infrastructure import payluk_checkout_service as service
from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_capture_models import (
    PaylukCaptureApplication,
    PaylukCaptureCheckpoint,
)
from api.infrastructure.payluk_capture_workflow import step_capture
from api.infrastructure.payluk_customers import CustomerProfile
from api.infrastructure.payluk_persistence import onboard_customer
from api.modules.commerce import orders
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings

router = APIRouter(tags=["Payluk checkout"])
limit = BrowserRateLimit(times=12, minutes=1)


def enabled():
    try:
        service.enabled(settings)
    except ValueError:
        raise HTTPException(
            404, "Payluk checkout is disabled", headers=PRIVATE
        ) from None


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledged: StrictBool
    notice_version: Literal["martsplaza-payluk-v1", "martsplaza-payluk-sandbox-v1"]
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9]{10,14}$", repr=False)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    acknowledged: StrictBool


@router.get("/profile")
def profile_status(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    if not settings.PAYLUK_SANDBOX_CHECKOUT_ENABLED:
        response.headers.update(PRIVATE)
        return {"enabled": False}
    enabled()
    response.headers.update(PRIVATE)
    state = "profile_required"
    try:
        service.binding(db, user.id, settings)
        state = "verified"
    except (ValueError, HTTPException):
        pass
    return {"enabled": True, "state": state, "phone_required": not bool(user.phone), "environment": service.provider_environment(settings)}


@router.post("/profile", dependencies=[Depends(limit)])
async def enroll(
    body: Profile,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    if body.acknowledged is not True:
        raise HTTPException(
            422, "Confirm the Payluk data-sharing notice", headers=PRIVATE
        )
    actor = user.id
    if body.phone:
        try:
            phone = CustomerProfile(
                user.first_name, user.last_name, user.email, body.phone
            ).phone
        except ValueError:
            raise HTTPException(
                422, "Enter a valid Nigerian phone number", headers=PRIVATE
            ) from None
        if (
            user.phone
            and CustomerProfile(
                user.first_name, user.last_name, user.email, user.phone
            ).phone
            != phone
        ):
            raise HTTPException(
                409,
                "Update your phone number in Account Profile before continuing",
                headers=PRIVATE,
            )
        if not user.phone:
            user.phone = phone
    db.commit()
    with SessionLocal.begin() as transaction:
        lease, _due = budget.reserve(
            transaction,
            settings.model_copy(update={"PAYLUK_VERIFICATION_LEASE_SECONDS": 90}),
        )
    if not lease:
        raise HTTPException(
            429, "Profile checks are busy. Try again shortly", headers=PRIVATE
        )
    try:
        result = await run_in_threadpool(
            onboard_customer,
            SessionLocal,
            actor_id=actor,
            user_id=actor,
            consent_version=body.notice_version,
            config=settings,
        )
    finally:
        budget.release(SessionLocal, settings, lease)
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/continue", dependencies=[Depends(limit)])
async def advance(
    order_id: UUID,
    body: Command,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    if body.acknowledged is not True:
        raise HTTPException(
            422, "Acknowledge the payment notice before continuing", headers=PRIVATE
        )
    actor = user.id
    db.rollback()
    try:
        result = await service.advance(
            SessionLocal, actor, order_id, body.client_id, settings
        )
    except ValueError as exc:
        is_expired = False
        is_paid = False
        try:
            with SessionLocal() as db_check:
                ord_row = db_check.get(CheckoutOrder, order_id)
                if ord_row:
                    if ord_row.status in {"paid", "completed"}:
                        is_paid = True
                    elif ord_row.expires_at <= utcnow() or ord_row.status in {"expired", "cancelled"}:
                        is_expired = True
                    else:
                        att = db_check.scalar(
                            select(PaymentAttempt)
                            .where(PaymentAttempt.order_id == order_id)
                            .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc())
                            .limit(1)
                        )
                        if att and (att.expires_at <= utcnow() or att.state == "confirmed"):
                            if att.state == "confirmed":
                                is_paid = True
                            else:
                                is_expired = True
        except Exception:
            pass

        if is_paid:
            detail = "This order's payment has already been confirmed. Refresh payment status to view the updated order."
        elif is_expired or "expired" in str(exc).lower():
            detail = "This order's payment window has expired. Add the items back to your cart to place a new order."
        else:
            detail = "Checkout could not be verified. No automatic resubmission; review the existing order."

        raise HTTPException(
            409,
            detail,
            headers=PRIVATE,
        ) from None
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/sync", dependencies=[Depends(limit)])
async def sync_order(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    order = orders.owned(db, user.id, order_id)
    if order.status in {"paid", "cancelled", "refund_required", "fulfilled", "completed"}:
        response.headers.update(PRIVATE)
        return orders.read(db, user.id, order_id)

    attempt = db.scalar(
        select(PaymentAttempt)
        .where(
            PaymentAttempt.order_id == order_id,
            PaymentAttempt.provider == "payluk",
        )
        .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc())
    )
    if not attempt or attempt.state == "confirmed":
        response.headers.update(PRIVATE)
        return orders.read(db, user.id, order_id)

    checkpoint = db.get(PaylukCaptureCheckpoint, attempt.id)
    if not checkpoint or checkpoint.state == "review":
        response.headers.update(PRIVATE)
        return orders.read(db, user.id, order_id)

    now = utcnow()
    if checkpoint.state != "verified":
        with SessionLocal.begin() as transaction:
            cp = transaction.get(PaylukCaptureCheckpoint, attempt.id, with_for_update=True)
            if cp and cp.state not in {"verified", "review"}:
                if cp.state == "reading" and cp.lease_until and cp.lease_until <= now:
                    cp.state = "pending"
                    cp.claim_id = None
                    cp.lease_until = None
                if cp.state == "pending":
                    cp.next_at = now

        try:
            await step_capture(SessionLocal, user.id, attempt.id, config=settings)
        except Exception:
            pass

        with SessionLocal() as transaction:
            cp = transaction.get(PaylukCaptureCheckpoint, attempt.id)
            needs_step_2 = bool(cp and cp.phase == "payment" and cp.state == "pending")

        if needs_step_2:
            with SessionLocal.begin() as transaction:
                cp = transaction.get(PaylukCaptureCheckpoint, attempt.id, with_for_update=True)
                if cp and cp.state == "pending":
                    cp.next_at = utcnow()
            try:
                await step_capture(SessionLocal, user.id, attempt.id, config=settings)
            except Exception:
                pass

    with SessionLocal.begin() as transaction:
        cp = transaction.get(PaylukCaptureCheckpoint, attempt.id, with_for_update=True)
        if cp and cp.state == "verified":
            try:
                apply_capture(transaction, user.id, attempt.id, config=settings, now=utcnow())
                app_row = transaction.get(PaylukCaptureApplication, attempt.id)
                if app_row:
                    app_row.state = "applied"
                    app_row.reason = None
                    app_row.updated_at = utcnow()
            except Exception:
                pass

    with SessionLocal() as transaction:
        result = orders.read(transaction, user.id, order_id)

    response.headers.update(PRIVATE)
    return result
