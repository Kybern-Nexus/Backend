"""Authenticated shared Payluk checkout with explicit profile-sharing consent."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.infrastructure import payluk_budget as budget
from api.infrastructure import payluk_sandbox as service
from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.payluk_customers import CustomerProfile
from api.infrastructure.payluk_persistence import onboard_customer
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
                "Update your existing phone through account support",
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
    except ValueError:
        raise HTTPException(
            409,
            "Checkout could not be verified. No automatic resubmission; review the existing order.",
            headers=PRIVATE,
        ) from None
    response.headers.update(PRIVATE)
    return result
