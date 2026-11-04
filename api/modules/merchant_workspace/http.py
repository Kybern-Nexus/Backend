"""Merchant workspace reads never accept an owner/store identity from clients."""

from fastapi import APIRouter, Depends, Response, Query
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, PRIVATE
from api.v1.database.db import get_db
from . import catalog

router = APIRouter(prefix="/api/v1/merchant/workspace", tags=["Merchant workspace"])


@router.get("/catalog")
def catalog_health(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return catalog.summary(db, user)


@router.get("/operations")
def operations_summary(
    response: Response,
    days: int = Query(7, ge=1, le=30),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from . import operations

    response.headers.update(PRIVATE)
    return operations.summary(db, user, days)
