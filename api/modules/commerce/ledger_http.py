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
    store = merchant_store(db, user)
    response.headers.update(PRIVATE)
    return {
        "store_name": store.store_name,
        "status": "verification_unavailable",
        "withdrawals_enabled": False,
        "verification_available": False,
        "message": "Withdrawals are not available yet. Your verification status will appear here when they become available.",
    }


@router.post("/payouts")
def request_payout(
    body: PayoutIntent,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    merchant_store(db, user)
    # No browser flag, synthetic internal attestation or environment key can
    # substitute for accepted custody/eligibility/provider integration.
    raise HTTPException(
        503,
        "Withdrawals are not available yet. No payout was initiated.",
        headers=PRIVATE,
    )


@router.get("/payouts")
def payout_listing(
    response: Response,
    page: int = 1,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    import base64
    from sqlalchemy import select, func
    from .payout_models import PayoutRequest
    from .service import reject

    store = merchant_store(db, user)
    if not 1 <= page <= 500:
        reject("Choose a valid payout page", 422)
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
        "withdrawals_enabled": False,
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
