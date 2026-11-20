"""Private merchant proceeds read; no public journal/transfer authority."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, PRIVATE
from api.v1.database.db import get_db
from .ledger import merchant_summary

router = APIRouter(prefix="/api/v1/commerce", tags=["Merchant accounting"])


@router.get("/proceeds")
def proceeds(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return merchant_summary(db, user)


from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from fastapi import Request, HTTPException
from api.infrastructure.identity.http import check_csrf
from api.modules.catalog.precision import MAX_MONEY
from .fulfilment import merchant_store


class PayoutIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    amount_minor: Annotated[int, Field(strict=True, gt=0, le=MAX_MONEY)]


@router.get("/payouts/eligibility")
def payout_eligibility(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    from api.infrastructure.payluk_seller_bank import status
    from api.v1.utils.config import settings
    return status(db,user,settings)


@router.post("/payouts")
def request_payout(
    body: PayoutIntent,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    store = merchant_store(db, user)
    from datetime import timedelta
    from uuid import uuid4
    from api.infrastructure.jobs.models import utcnow
    from api.infrastructure.payluk_seller_bank import status as bank_status, latest as latest_bank
    from api.modules.catalog import precision as catalog_precision
    from api.v1.utils.config import settings
    from . import ledger, payouts
    from .payouts import Request as PayoutCommand, TrustedPayoutQuote

    elig = bank_status(db, user, settings)
    if not elig.get("withdrawals_enabled"):
        raise HTTPException(
            400,
            elig.get("message")
            or "Withdrawals are not enabled. Confirm your payout bank details first.",
            headers=PRIVATE,
        )

    if body.amount_minor < 100000:
        raise HTTPException(
            422,
            "Minimum payout amount is ₦1,000.",
            headers=PRIVATE,
        )

    summary = ledger.merchant_summary(db, user)
    available = int(summary.get("available_minor") or 0)
    if body.amount_minor > available:
        raise HTTPException(
            409,
            "Requested amount exceeds eligible available proceeds.",
            headers=PRIVATE,
        )

    bank_row = latest_bank(db, store.id, user.id)
    if not bank_row or bank_row.state != "confirmed":
        raise HTTPException(
            400,
            "Confirmed bank account required for payout.",
            headers=PRIVATE,
        )

    beneficiary_token = f"payluk:bank:{bank_row.id}"
    now = utcnow()
    fee_minor = 0
    bank_net_minor = body.amount_minor - fee_minor

    quote = TrustedPayoutQuote(
        store_id=store.id,
        provider="payluk",
        beneficiary_token=beneficiary_token,
        quote_id=f"quote_{uuid4().hex[:16]}",
        amount_minor=body.amount_minor,
        fee_minor=fee_minor,
        bank_net_minor=bank_net_minor,
        min_amount_minor=100000,
        max_amount_minor=catalog_precision.MAX_MONEY,
        currency="NGN",
        issued_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    cmd = PayoutCommand(client_id=body.client_id, amount_minor=body.amount_minor)
    result = payouts.request(db, user, cmd, quote, now=now)
    db.commit()
    result["withdrawals_enabled"] = True
    return result


@router.get("/payouts")
def payout_listing(
    response: Response,
    page: int = 1,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    import base64
    from sqlalchemy import select, func
    from api.infrastructure.payluk_seller_bank import status as bank_status
    from api.v1.utils.config import settings
    from .payout_models import PayoutRequest
    from .service import reject

    store = merchant_store(db, user)
    if not 1 <= page <= 500:
        reject("Choose a valid payout page", 422)
    elig = bank_status(db, user, settings)
    withdrawals_enabled = bool(elig.get("withdrawals_enabled"))
    query = select(PayoutRequest).where(PayoutRequest.store_id == store.id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(
        db.scalars(
            query.order_by(PayoutRequest.created_at.desc(), PayoutRequest.id.desc())
            .offset((page - 1) * 20)
            .limit(20)
        )
    )
    from .execution_models import PayoutDispatch

    executions = {
        entry.payout_id: entry.phase
        for entry in db.scalars(
            select(PayoutDispatch).where(
                PayoutDispatch.payout_id.in_([row.id for row in rows])
            )
        )
    }
    response.headers.update(PRIVATE)
    return {
        "store_name": store.store_name,
        "withdrawals_enabled": withdrawals_enabled,
        "total": total,
        "page_size": 20,
        "items": [
            {
                "id": str(row.id),
                "reference": "MP-P-"
                + base64.b32encode(row.id.bytes).decode().rstrip("="),
                "state": row.state,
                "execution_status": executions.get(
                    row.id,
                    "queued"
                    if row.state in {"requested", "submitting", "unknown", "pending"}
                    else "not_scheduled",
                ),
                "amount_minor": str(row.amount_minor),
                "fee_minor": str(row.fee_minor),
                "bank_net_minor": str(row.bank_net_minor),
                "currency": row.currency,
                "returned_minor": str(row.returned_minor)
                if row.returned_minor is not None
                else None,
                "created_at": row.created_at,
                "reconciliation_required": row.reconciliation_required,
                "restoration_pending": row.state == "failed"
                and row.restored_at is None,
            }
            for row in rows
        ],
    }
