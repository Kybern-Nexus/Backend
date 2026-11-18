"""Cookie/CSRF merchant-owned bank setup. Bank confirmation never approves KYC."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.infrastructure import payluk_seller_bank as service
from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings

router = APIRouter(
    prefix="/api/v1/commerce/payouts/setup", tags=["Merchant payout bank setup"]
)
limit = BrowserRateLimit(times=6, minutes=1)


def protected(request, db):
    check_csrf(request, db)
    age = utcnow() - request.state.browser_session.authenticated_at
    if not timedelta(0) <= age <= timedelta(minutes=15):
        raise HTTPException(
            403,
            "Sign in again before setting up or changing your payout bank",
            headers=PRIVATE,
        )
    try:
        service.configure(settings)
    except ValueError:
        raise HTTPException(
            503, "Payout bank setup is not available yet", headers=PRIVATE
        ) from None


class Acknowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledged: StrictBool


class Enroll(Acknowledge):
    client_id: UUID
    notice_version: Literal["martsplaza-seller-payluk-profile-v1"]
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9]{10,14}$", repr=False)


@router.get("/banks", dependencies=[Depends(limit)])
async def banks(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    actor = user.id
    db.rollback()
    try:
        value = await service.banks(SessionLocal, actor, settings)
    except ValueError:
        raise HTTPException(
            503, "Payout bank setup is not available yet", headers=PRIVATE
        ) from None
    response.headers.update(PRIVATE)
    return {"banks": value}


@router.post("/profile", dependencies=[Depends(limit)])
async def profile(
    body: Enroll,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    protected(request, db)
    actor = user.id
    db.rollback()
    try:
        value = await run_in_threadpool(
            service.enroll,
            SessionLocal,
            actor,
            body.acknowledged,
            settings,
            client_id=body.client_id,
            phone=body.phone,
        )
    except ValueError:
        raise HTTPException(
            503, "Payment-profile setup is unavailable", headers=PRIVATE
        ) from None
    response.headers.update(PRIVATE)
    return value


@router.post("/resolve", dependencies=[Depends(limit)])
async def resolve(
    body: service.Resolve,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    protected(request, db)
    actor = user.id
    db.rollback()
    value = await service.resolve(SessionLocal, actor, body, settings)
    response.headers.update(PRIVATE)
    return value


@router.post("/{bank_id}/confirm", dependencies=[Depends(limit)])
def confirm(
    bank_id: UUID,
    body: Acknowledge,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    protected(request, db)
    value = service.confirm(db, user.id, bank_id, body.acknowledged, settings)
    db.commit()
    response.headers.update(PRIVATE)
    return value
