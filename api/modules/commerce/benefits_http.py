# ruff: noqa: B008
"""Own-account benefit facts only; no eligibility or activation writer."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, current_user
from api.v1.database.db import get_db

from .benefits import merchant_status

router = APIRouter(
    prefix="/api/v1/commerce/merchant-benefits", tags=["Merchant benefits"]
)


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
