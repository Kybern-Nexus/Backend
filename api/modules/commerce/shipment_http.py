"""Cookie-owned fulfilment and buyer-held handover; never financial release."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, check_csrf, PRIVATE
from api.v1.database.db import SessionLocal, get_db
from . import shipments
from .order_models import CheckoutOrder

router = APIRouter(prefix="/api/v1/commerce/fulfilments", tags=["Merchant fulfilment"])


@router.get("/merchant")
def listing(
    response: Response,
    page: int = Query(default=1, ge=1, le=500),
    state: Literal["all", "preparing", "packed", "dispatched"] = "all",
    method: Literal["all", "pickup", "delivery"] = "all",
    q: str = Query(default="", max_length=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return shipments.merchant_listing(
        db, user, page=page, state=state, query=q, method=method
    )


@router.get("/merchant/{order_id}")
def detail(
    order_id: str,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    try:
        ident = UUID(order_id)
    except ValueError:
        ident = db.scalar(
            select(CheckoutOrder.id).where(
                CheckoutOrder.reference == order_id.strip()
            )
        )
        if not ident:
            raise HTTPException(404, "Order not found") from None
    return shipments.merchant_read(db, user, ident)


@router.post("/merchant/{order_id}/pack")
def pack(
    order_id: UUID,
    body: shipments.Packing,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    shipments.advance(db, user, order_id, body)
    result = shipments.merchant_read(db, user, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/merchant/{order_id}/dispatch")
def dispatch(
    order_id: UUID,
    body: shipments.Dispatch,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    from .order_models import CheckoutOrder
    from . import fulfilment_scope
    from api.modules.shipping import collection
    from api.v1.utils.config import settings

    store = shipments.merchant_store(db, user)
    order = db.scalar(select(CheckoutOrder).where(
        CheckoutOrder.id == order_id, CheckoutOrder.store_id == store.id
    ).with_for_update())
    if not order:
        raise HTTPException(404, "Order unavailable", headers=PRIVATE)
    from .shipment_models import FulfilmentEvent

    previous = db.scalar(select(FulfilmentEvent).where(
        FulfilmentEvent.order_id == order.id,
        FulfilmentEvent.client_id == body.client_id,
        FulfilmentEvent.kind == "dispatched",
    ))
    command = (
        body.model_copy(update={key: previous.data.get(key, "") for key in ("carrier", "tracking_reference")})
        if previous else collection.confirm(db, order, fulfilment_scope.plan(db, order), body, settings)
    )
    shipments.advance(db, user, order_id, command)
    from . import receipts

    receipts.ensure_ondo_local_evidence(db, order_id)
    result = shipments.merchant_read(db, user, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


class AutoShip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    expected_scope_version: UUID | None = None


@router.post("/merchant/{order_id}/ship")
async def ship_with_martsplaza(
    order_id: UUID,
    body: AutoShip,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    from api.v1.utils.config import settings
    from api.modules.shipping import booking

    if not settings.SHIPPING_ENABLED:
        raise HTTPException(503, "MartsPlaza delivery is currently unavailable", headers=PRIVATE)
    try:
        booking.configure(settings)
    except ValueError:
        raise HTTPException(503, "MartsPlaza delivery is currently unavailable", headers=PRIVATE) from None
    from .order_models import CheckoutOrder
    from api.modules.shipping.paid_parcels import preflight
    store = shipments.merchant_store(db, user)
    order = db.get(CheckoutOrder, order_id)
    if not order or order.store_id != store.id:
        raise HTTPException(404, "Order unavailable", headers=PRIVATE)
    preflight(db, order, command=body)
    db.rollback()
    await booking.auto_ship_order(SessionLocal, user.id, order_id, settings)
    # A label is a booking, not physical collection. The seller records actual
    # handover separately; courier tracking is independent evidence.
    result = shipments.merchant_read(db, user, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


# Every lifecycle mutation shares cookie ownership, CSRF and private-cache rules.
from . import shipment_lifecycle as lifecycle
from fastapi.responses import JSONResponse


def mutate(order_id, body, request, response, user, db, kind, merchant):
    check_csrf(request, db)
    result = lifecycle.perform(db, user, order_id, kind, body, merchant=merchant)
    if "error" in result:
        db.commit()  # Persist failed-code budget even though the response is an error.
        return JSONResponse(
            {"detail": result["error"]}, status_code=result["status"], headers=PRIVATE
        )
    if merchant:
        result = shipments.merchant_read(db, user, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


def endpoint(kind, merchant, schema):
    # Explicit annotations keep FastAPI's generated request schema strict.
    def call(
        order_id: UUID,
        body,
        request: Request,
        response: Response,
        user=Depends(current_user),
        db: Session = Depends(get_db),
    ):
        return mutate(order_id, body, request, response, user, db, kind, merchant)

    call.__annotations__["body"] = schema
    call.__name__ = ("merchant_" if merchant else "buyer_") + kind
    return call


for path, kind, schema in [
    ("ready", "ready", lifecycle.Command),
    ("extension", "extension_proposed", lifecycle.Extension),
    ("cancel", "cancel_requested", lifecycle.Command),
    ("handover", "handover", lifecycle.Handover),
]:
    router.add_api_route(
        "/merchant/{order_id}/" + path, endpoint(kind, True, schema), methods=["POST"]
    )

for path, kind, schema in [
    ("notice", "notice", lifecycle.Command),
    ("extension", "extension_decision", lifecycle.Decision),
    ("cancel", "cancel_requested", lifecycle.Command),
    ("code", "code", lifecycle.Command),
]:
    router.add_api_route(
        "/buyer/{order_id}/" + path, endpoint(kind, False, schema), methods=["POST"]
    )
