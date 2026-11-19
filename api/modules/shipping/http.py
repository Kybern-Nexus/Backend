"""Cookie/CSRF merchant sandbox preparation. No booking or payment authority."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings

from . import schemas, service
from .models import ShippingOperation

router = APIRouter(prefix="/api/v1/commerce/shipping-test", tags=["Shipping sandbox"])
limit = BrowserRateLimit(times=10, minutes=1)


def enabled():
    try:
        service.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Shipping sandbox is disabled", headers=PRIVATE
        ) from None


@router.get("")
def overview(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    if not settings.SHIPPING_SANDBOX_ENABLED:
        return {"enabled": False}
    enabled()
    _, store = service.owner(db, user.id)
    values = list(
        db.scalars(
            select(ShippingOperation)
            .where(
                ShippingOperation.actor_id == user.id,
                ShippingOperation.store_id == store.id,
            )
            .order_by(ShippingOperation.created_at.desc())
            .limit(25)
        )
    )
    return {
        "enabled": True,
        "provider": settings.SHIPPING_PROVIDER.capitalize(),
        "environment": "sandbox",
        "store_name": store.store_name,
        "allowed_cities": settings.SHIPPING_ALLOWED_CITIES,
        "allowed_states": settings.SHIPPING_ALLOWED_STATES,
        "booking_available": False,
        "checkout_usable": False,
        "operations": [service.view(row, settings) for row in values],
    }


@router.get("/categories", dependencies=[Depends(limit)])
async def categories(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    enabled()
    actor = user.id
    db.rollback()
    try:
        values = await service.categories(SessionLocal, actor, settings)
    except ValueError:
        raise HTTPException(
            503, "Shipping categories could not be verified", headers=PRIVATE
        ) from None
    response.headers.update(PRIVATE)
    return {"categories": values}


@router.get("/operations/{ident}")
def detail(
    ident: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    response.headers.update(PRIVATE)
    return service.view(service.owned(db, user.id, ident, settings), settings)


@router.post("/addresses", status_code=201, dependencies=[Depends(limit)])
async def address(
    body: schemas.Address,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    actor = user.id
    db.rollback()
    result = await service.prepare(SessionLocal, actor, "address", body, settings)
    response.headers.update(PRIVATE)
    return result


@router.post("/quotes", status_code=201, dependencies=[Depends(limit)])
async def quote(
    body: schemas.Quote,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    actor = user.id
    db.rollback()
    result = await service.prepare(SessionLocal, actor, "quote", body, settings)
    response.headers.update(PRIVATE)
    return result
