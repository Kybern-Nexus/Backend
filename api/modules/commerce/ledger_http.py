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
