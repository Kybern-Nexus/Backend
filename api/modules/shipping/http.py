"""Cookie/CSRF merchant shipping preparation, booking and canonical refresh."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings

from . import booking, schemas, service, tracking
from .models import ShippingBooking, ShippingOperation, ShippingTrackingCursor
from .packing import Update as ShippingSettingsUpdate

router = APIRouter(tags=["Courier delivery"])
limit = BrowserRateLimit(times=10, minutes=1)


def enabled():
    try:
        service.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Courier delivery is disabled", headers=PRIVATE
        ) from None


@router.get("")
def overview(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    if not settings.SHIPPING_ENABLED:
        return {"enabled": False}
    enabled()
    _, store = service.owner(db, user.id)
    values = list(
        db.scalars(
            select(ShippingOperation)
            .where(
                ShippingOperation.actor_id == user.id,
                ShippingOperation.store_id == store.id,
                ShippingOperation.scope == service.scope(settings),
            )
            .order_by(ShippingOperation.created_at.desc())
            .limit(25)
        )
    )
    bookings = list(
        db.scalars(
            select(ShippingBooking)
            .where(
                ShippingBooking.actor_id == user.id,
                ShippingBooking.store_id == store.id,
                ShippingBooking.scope == service.scope(settings),
            )
            .order_by(ShippingBooking.created_at.desc())
            .limit(25)
        )
    )
    cursors = (
        {
            row.booking_id: row
            for row in db.scalars(
                select(ShippingTrackingCursor).where(
                    ShippingTrackingCursor.booking_id.in_([row.id for row in bookings])
                )
            )
        }
        if bookings
        else {}
    )
    return {
        "enabled": True,
        "provider": settings.SHIPPING_PROVIDER.capitalize(),
        "environment": service.provider_environment(settings),
        "store_name": store.store_name,
        "allowed_cities": settings.SHIPPING_ALLOWED_CITIES,
        "allowed_states": settings.SHIPPING_ALLOWED_STATES,
        "booking_available": settings.SHIPPING_BOOKING_ENABLED,
        "checkout_usable": bool(settings.SHIPPING_ENABLED),
        "operations": [service.view(row, settings) for row in values],
        "bookings": [
            {
                **booking.view(row, settings),
                "tracking": tracking.view(
                    db, row, settings, cursor=cursors.get(row.id)
                ),
            }
            for row in bookings
        ],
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


@router.post("/quotes/{ident}/book", dependencies=[Depends(limit)])
async def book(
    ident: UUID,
    body: schemas.Book,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    actor = user.id
    db.rollback()
    try:
        booking.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Shipping booking is disabled", headers=PRIVATE
        ) from None
    result = await booking.book(SessionLocal, actor, ident, body, settings)
    response.headers.update(PRIVATE)
    return result


@router.post("/bookings/{ident}/refresh", dependencies=[Depends(limit)])
async def refresh_booking(
    ident: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    actor = user.id
    db.rollback()
    try:
        service.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Shipping booking is disabled", headers=PRIVATE
        ) from None
    result = await booking.refresh(SessionLocal, actor, ident, settings)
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


@router.post("/checkout-rates", dependencies=[Depends(limit)])
async def checkout_rates(
    body: schemas.CheckoutRates,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    actor = user.id
    db.rollback()
    result = await service.checkout_rates(SessionLocal, actor, body, settings)
    response.headers.update(PRIVATE)
    return result


@router.get("/orders/{order_id}/prefill")
def order_prefill(
    order_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    response.headers.update(PRIVATE)
    _, store = service.owner(db, user.id)
    from api.modules.commerce.order_models import CheckoutOrder

    order = db.get(CheckoutOrder, order_id)
    if (
        not order
        or order.store_id != store.id
        or order.status != "paid"
        or (order.snapshot.get("fulfilment") or {}).get("method") != "delivery"
    ):
        raise HTTPException(
            404, "Paid delivery order unavailable for shipping booking", headers=PRIVATE
        )
    fulfilment_info = order.snapshot.get("fulfilment") or {}
    address = fulfilment_info.get("address") or {}
    root_id = (fulfilment_info.get("terms") or {}).get("shipping_quote_id")
    root = db.get(ShippingOperation, UUID(root_id)) if root_id else None
    if not root or root.store_id != order.store_id or root.actor_id != order.buyer_id:
        raise HTTPException(409, "The original delivery plan needs MartsPlaza review", headers=PRIVATE)
    import json

    from . import crypto
    frozen = json.loads(crypto.open_text(root.encrypted_request, service.aad(root, "request"), settings)).get("packing")
    if not frozen:
        raise HTTPException(409, "This order predates confirmed packing details and needs MartsPlaza review", headers=PRIVATE)
    existing_booking = db.scalar(
        select(ShippingBooking)
        .where(
            ShippingBooking.order_id == order.id,
            ShippingBooking.store_id == store.id,
        )
        .order_by(ShippingBooking.created_at.desc())
        .limit(1)
    )
    cursor = (
        db.get(ShippingTrackingCursor, existing_booking.id)
        if existing_booking
        else None
    )
    return {
        "order_id": str(order.id),
        "order_reference": order.reference,
        "recipient_address": {
            "label": address.get("recipient") or f"Order {order.reference}",
            "phone": address.get("phone") or "",
            "line": address.get("line") or "",
            "city": address.get("city") or "",
            "state": address.get("state") or "",
        },
        "store_address": frozen["origin"]["line"],
        "parcels": frozen["parcels"],
        "package_items": [item for parcel in frozen["parcels"] for item in parcel["package_items"]],
        "booking": (
            {
                **booking.view(existing_booking, settings),
                "tracking": tracking.view(
                    db, existing_booking, settings, cursor=cursor
                ),
            }
            if existing_booking
            else None
        ),
    }


@router.get("/settings")
def shipping_settings(
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from . import packing
    response.headers.update(PRIVATE)
    return packing.merchant_view(db, user)


@router.put("/settings", dependencies=[Depends(limit)])
def save_shipping_settings(
    body: ShippingSettingsUpdate,
    request: Request,
    response: Response,
    user: Annotated[Any, Depends(current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    from . import packing
    response.headers.update(PRIVATE)
    check_csrf(request, db)
    value = packing.update(db, user, body)
    db.commit()
    return value


@router.get("/bookings/{ident}/waybill")
def open_waybill(ident: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    from fastapi.responses import RedirectResponse
    from .documents import waybill

    enabled()
    row = booking.owned(db, user.id, ident, settings)
    try:
        url = waybill(row, settings)
    except (ValueError, KeyError, TypeError):
        url = None
    if url is None:
        raise HTTPException(404, "Waybill unavailable. Refresh the booking or contact support.", headers=PRIVATE)
    return RedirectResponse(url, status_code=303, headers={**PRIVATE, "Referrer-Policy":"no-referrer"})
