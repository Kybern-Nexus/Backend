"""Private buyer debt balances and exact consent; no client financial authority."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.v1.database.db import get_db

from . import checkout, store_credit

router = APIRouter(
    prefix="/api/v1/commerce/store-credit", tags=["Same-store refund credit"]
)
limit = BrowserRateLimit(times=6, minutes=1)


class Accept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledged: StrictBool
    expected_minor: int = Field(strict=True, gt=0, le=9007199254740991)
    policy: Literal["same-seller-refund-debt-v1"]


@router.get("/stores/{store_id}")
def balance(
    store_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    checkout.buyer(db, user.id)
    result = store_credit.balance(db, user.id, store_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/refunds/{reference}/accept", dependencies=[Depends(limit)])
def accept(
    reference: str,
    body: Accept,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    checkout.buyer(db, user.id)
    row = store_credit.accept_shortfall(
        db,
        user.id,
        reference,
        acknowledged=body.acknowledged,
        expected_minor=body.expected_minor,
    )
    result = {
        "accepted": True,
        "amount_minor": row.amount_minor,
        "policy": row.policy,
        "cash_wallet": False,
    }
    db.commit()
    response.headers.update(PRIVATE)
    return result
