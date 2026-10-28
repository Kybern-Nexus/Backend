"""Cookie-owned unpaid orders; buyer responses never contain private estimates."""

from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, Request, Response, Query
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, check_csrf, PRIVATE
from api.v1.database.db import get_db
from api.modules.catalog.observability import observed
from . import orders

router = APIRouter(prefix="/api/v1/commerce", tags=["Checkout orders"])


@router.post("/cart/checkouts/{review_id}/submit", status_code=201)
@observed("checkout.submit")
def submit(
    review_id: UUID,
    body: orders.Submit,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.submit(db, user.id, review_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/orders")
def listing(
    response: Response,
    page: int = Query(default=1, ge=1, le=500),
    state: Literal[
        "all",
        "unpaid",
        "cancelled",
        "expired",
        "payment_pending",
        "paid",
        "refund_required",
        "refunded",
    ] = "all",
    q: str = Query(default="", max_length=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return orders.listing(db, user.id, page=page, state=state, query=q)


@router.get("/orders/{order_id}")
def read(
    order_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return orders.read(db, user.id, order_id)


@router.post("/orders/{order_id}/cancel")
@observed("checkout.cancel_unpaid")
def cancel(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.cancel(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/validate")
@observed("checkout.order_validate")
def validate(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.validate(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/payment")
def initiate_payment(
    order_id: UUID,
    body: orders.Submit,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from fastapi import HTTPException

    check_csrf(request, db)
    orders.owned(db, user.id, order_id)
    raise HTTPException(
        503, "Payment is not available yet. No charge was initiated.", headers=PRIVATE
    )


from . import receipts


@router.post("/orders/{order_id}/receipt")
def confirm_receipt(
    order_id: UUID,
    body: receipts.Confirm,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    receipts.confirm(db, user.id, order_id, body)
    result = orders.read(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result
