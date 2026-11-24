from typing import Annotated, Any

"""Private merchant proceeds read; no public journal/transfer authority."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, current_user
from api.v1.database.db import get_db

from .ledger import merchant_summary

router = APIRouter(prefix="/api/v1/commerce", tags=["Merchant accounting"])


@router.get("/proceeds")
def proceeds(
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    response.headers.update(PRIVATE)
    return merchant_summary(db, user)


from uuid import UUID

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from api.infrastructure.identity.http import check_csrf
from api.modules.catalog.precision import MAX_MONEY

from .fulfilment import merchant_store


class PayoutQuoteIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    amount_minor: Annotated[int, Field(strict=True, ge=100000, le=MAX_MONEY)]


class PayoutIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    quote_id: UUID
    quote_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    acknowledged: bool = Field(strict=True)


@router.get("/payouts/eligibility")
def payout_eligibility(
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    response.headers.update(PRIVATE)
    from api.infrastructure.payluk_seller_bank import status
    from api.v1.utils.config import settings

    result = status(db, user, settings)
    db.commit()
    return result


async def payout_limit(request: Request, user: Annotated[Any, Depends(current_user)]):
    """Authenticated budgets must be per merchant, not a shared empty email key."""
    import hashlib
    import hmac

    from fastapi import HTTPException
    from redis.exceptions import RedisError

    from api.infrastructure.identity.limiting import SCRIPT
    from api.v1.app.cart.managers.cart_manager import response
    from api.v1.utils.config import settings

    route = request.scope["route"].path
    peer = request.client.host if request.client else "unknown"

    def opaque(value):
        return hmac.new(
            settings.SECRET_KEY.get_secret_value().encode(),
            value.encode(),
            hashlib.sha256,
        ).hexdigest()

    keys = [
        f"payout-rate:{{martsplaza-payout}}:ip:{opaque(peer + route)}",
        f"payout-rate:{{martsplaza-payout}}:user:{opaque(str(user.id) + route)}",
    ]
    try:
        wait = await response.eval(
            SCRIPT, 2, *keys, settings.AUTH_RATE_IP_PER_MINUTE, 6
        )
    except RedisError:
        raise HTTPException(
            503, "Payout protection is temporarily unavailable", headers=PRIVATE
        ) from None
    if wait:
        raise HTTPException(
            429,
            "Too many payout checks. Try again shortly",
            headers={**PRIVATE, "Retry-After": str(wait)},
        )


@router.post("/payouts/quotes", dependencies=[Depends(payout_limit)])
async def quote_payout(
    body: PayoutQuoteIntent,
    request: Request,
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from api.infrastructure import payluk_payout_quotes as service
    from api.v1.utils.config import settings

    check_csrf(request, db)
    response.headers.update(PRIVATE)
    return await service.prepare(db, user, body.client_id, body.amount_minor, settings)


@router.get("/payouts/quotes/{quote_id}", dependencies=[Depends(payout_limit)])
async def payout_quote(
    quote_id: UUID,
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from api.infrastructure import payluk_payout_quotes as service
    from api.v1.utils.config import settings

    row = service.owned(db, user, quote_id)
    response.headers.update(PRIVATE)
    return await service.prepare(
        db, user, row.client_id, row.amount_minor, settings, quote_id=quote_id
    )


@router.post("/payouts", dependencies=[Depends(payout_limit)])
def request_payout(
    body: PayoutIntent,
    request: Request,
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from api.infrastructure import payluk_payout_quotes as service
    from api.v1.utils.config import settings

    check_csrf(request, db)
    result = service.confirm(
        db,
        user,
        body.quote_id,
        body.quote_version,
        body.client_id,
        body.acknowledged,
        settings,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/payouts")
def payout_listing(
    response: Response,
    *,
    page: int = 1,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    import base64

    from sqlalchemy import func, select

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
