"""Own-account benefit facts only; no eligibility or activation writer."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, PRIVATE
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
    return merchant_status(db, user.id)
