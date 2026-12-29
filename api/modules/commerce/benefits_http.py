# ruff: noqa: B008
"""Own-account benefit facts and signed waitlist signup ingestion."""

from datetime import datetime
import hashlib
import hmac
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, current_user
from api.v1.database.db import get_db

from .benefits import merchant_status, record_waitlist_entry
from .waitlist_import import reconcile_known_activation

router = APIRouter(
    prefix="/api/v1/commerce/merchant-benefits", tags=["Merchant benefits"]
)


class WaitlistSyncPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    email: EmailStr
    role: Literal["buyer", "seller"]
    createdAt: datetime


@router.post("/waitlist-sync")
async def sync_waitlist_signup(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Signed server-to-server webhook from martsplaza-waitlist."""
    from api.v1.utils.config import settings

    secret = settings.WAITLIST_WEBHOOK_SECRET.get_secret_value().strip()
    if not secret:
        raise HTTPException(503, "Waitlist sync is not configured")
    raw = await request.body()
    provided = (request.headers.get("X-Waitlist-Signature") or "").strip()
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not provided or not hmac.compare_digest(expected, provided):
        raise HTTPException(403, "Invalid waitlist signature")
    try:
        payload = WaitlistSyncPayload.model_validate_json(raw)
    except Exception as exc:
        raise HTTPException(422, "Invalid waitlist payload") from exc
    try:
        record_waitlist_entry(
            db,
            email=str(payload.email),
            joined_at=payload.createdAt,
            source_ref=f"martsplaza-waitlist:{payload.id}",
        )
        reconciliation = reconcile_known_activation(db, str(payload.email))
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    response.headers.update(PRIVATE)
    return {"synced": True, "reconciliation": reconciliation}


@router.get("")
def read_status(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    from .rebates import summary

    benefit = merchant_status(db, user.id)
    from api.infrastructure.payluk import provider_environment
    from api.infrastructure.payluk_persistence import staging_config
    from api.v1.utils.config import settings

    try:
        staging_config(settings, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
        rebates = summary(
            db,
            user.id,
            merchant_id=settings.PAYLUK_MERCHANT_ID,
            environment=provider_environment(settings),
        )
    except ValueError:
        rebates = {
            "pending_minor": None,
            "review_minor": None,
            "automatic_payment_enabled": False,
            "status": "provider_unavailable",
            "currency": "NGN",
        }
    return {**benefit, "rebates": rebates}
