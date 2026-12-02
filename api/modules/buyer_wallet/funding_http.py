"""Merchant-owned refund transfers; exact fee consent, CSRF and recent sign-in."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.catalog.service import owned_store
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.store_credit_models import StoreCredit
from api.v1.database.db import get_db
from api.v1.utils.config import settings

from . import funding
from .funding_models import RefundFunding
from .http import enabled, recent
from .models import WalletRefund

router = APIRouter(
    prefix="/api/v1/commerce/refund-funding", tags=["Seller refund funding"]
)
limit = BrowserRateLimit(times=6, minutes=1)


class Prepare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_minor: int = Field(strict=True, gt=0, le=9007199254740991)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    acknowledged: StrictBool


@router.get("")
def overview(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    store = owned_store(db, user)
    refs = list(
        db.scalars(
            select(WalletRefund)
            .join(CheckoutOrder, CheckoutOrder.id == WalletRefund.order_id)
            .join(
                PaylukOrderBinding,
                PaylukOrderBinding.attempt_id == WalletRefund.attempt_id,
            )
            .join(
                PaylukCustomerBinding,
                PaylukCustomerBinding.id == PaylukOrderBinding.seller_binding_id,
            )
            .where(
                CheckoutOrder.store_id == store.id,
                PaylukCustomerBinding.user_id == user.id,
                WalletRefund.credential_scope == funding.credential_scope(settings),
            )
            .order_by(WalletRefund.created_at.desc())
            .limit(50)
        )
    )
    result = []
    for refund in refs:
        paid = funding.cash(db, refund.id)
        grant = db.scalar(select(StoreCredit).where(StoreCredit.refund_id == refund.id))
        pending = max(
            0,
            refund.expected_minor
            - refund.credited_minor
            - paid
            - (grant.amount_minor if grant else 0),
        )
        latest = db.scalar(
            select(RefundFunding)
            .where(RefundFunding.refund_id == refund.id)
            .order_by(RefundFunding.created_at.desc())
            .limit(1)
        )
        if pending or latest:
            order = db.get(CheckoutOrder, refund.order_id)
            ready = False
            if pending and not grant and refund.state == "partial":
                try:
                    funding.validate(db, refund, settings, latest)
                    ready = True
                except (HTTPException, ValueError):
                    ready = False
            current = funding.dto(latest) if latest else None
            if current and current["state"] == "quoted" and not ready:
                current["confirmation_required"] = False
                current["message"] = (
                    "Refund conditions changed. Review the case before confirming this payment."
                )
            result.append(
                {
                    "refund_reference": refund.reference,
                    "order_reference": order.reference,
                    "store_name": store.store_name,
                    "pending_minor": pending,
                    "store_credit_accepted": bool(grant),
                    "verification_state": refund.state,
                    "ready_for_funding": ready,
                    "funding": current,
                }
            )
    db.commit()
    response.headers.update(PRIVATE)
    return {"items": result}


@router.post("/{reference}/quotes", dependencies=[Depends(limit)])
def quote(
    reference: str,
    body: Prepare,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    row = funding.request(
        db, user, reference, body.client_id, body.expected_minor, settings
    )
    result = funding.dto(row)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/{reference}/confirm", dependencies=[Depends(limit)])
def confirm(
    reference: str,
    body: Confirm,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    recent(request, "confirming this refund payment")
    row = funding.confirm(
        db, user, reference, body.quote_version, body.acknowledged, settings
    )
    result = funding.dto(row)
    db.commit()
    response.headers.update(PRIVATE)
    return result
