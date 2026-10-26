"""Atomic one-store submission; provider funding and stock coordination stay gated."""

import base64
import copy
import hashlib
import json
import secrets
from datetime import timedelta
from api.v1.utils.config import settings
from uuid import UUID
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func, case, or_, cast, Text
from api.infrastructure.jobs.models import utcnow
from . import checkout
from .models import CheckoutReview
from .financial_models import CheckoutFinancialTerms
from .order_models import CheckoutOrder
from .schemas import PrepareCheckout
from .service import locked_cart, reject


class Submit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


def effective_status(row, now=None):
    return (
        "expired"
        if row.status == "unpaid" and row.expires_at <= (now or utcnow())
        else row.status
    )


def output(row):
    status = effective_status(row)
    return {
        "id": str(row.id),
        "reference": row.reference,
        "status": status,
        "snapshot": row.snapshot,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "retention_expires_at": row.expires_at
        + timedelta(days=settings.COMMERCE_RETENTION_DAYS),
        "payment_ready": False,
        "stock_secured": False,
        "fulfilment_authorized": False,
        "payment_status": "unavailable",
        "message": "This order is unpaid. Payment is not available yet, and stock is not reserved."
        if status == "unpaid"
        else "This unpaid order "
        + ("was cancelled." if status == "cancelled" else "has expired."),
    }


def submit(db, ident, review_id, body):
    checkout.buyer(db, ident)
    cart = locked_cart(db, ident)
    previous = db.scalar(
        select(CheckoutOrder).where(
            CheckoutOrder.buyer_id == ident, CheckoutOrder.client_id == body.client_id
        )
    )
    if previous:
        if previous.review_id != review_id:
            reject("This submission changed. Return to your checkout review.")
        return output(previous)
    previous = db.scalar(
        select(CheckoutOrder).where(
            CheckoutOrder.buyer_id == ident, CheckoutOrder.review_id == review_id
        )
    )
    if previous:
        return output(previous)
    review = db.scalar(
        select(CheckoutReview)
        .where(CheckoutReview.id == review_id, CheckoutReview.buyer_id == ident)
        .with_for_update()
    )
    if not review:
        reject("Checkout review unavailable", 404)
    now = utcnow()
    if review.expires_at <= now:
        reject("This review has expired. Prepare a new review from your cart.")
    snapshot, expiry = checkout.validate_selection(
        db, ident, PrepareCheckout.model_validate(review.request), cart, now
    )
    if any(snapshot.get(key) != value for key, value in review.snapshot.items()):
        reject("Checkout terms changed. Prepare a new review from your cart.")
    if snapshot["fulfilment_status"] != "confirmed":
        reject(
            "Choose confirmed delivery or pickup terms before submitting this order."
        )
    terms = db.get(CheckoutFinancialTerms, review.id)
    digest = hashlib.sha256(
        json.dumps(
            review.snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    if not terms or terms.review_digest != digest:
        reject("Financial review needs confirmation. Prepare a new checkout review.")
    # Review estimates stay estimates. No commission lock, provider fee guess,
    # stock hold, fulfilment event or payment session is created here.
    order = CheckoutOrder(
        buyer_id=ident,
        store_id=review.store_id,
        review_id=review.id,
        client_id=body.client_id,
        reference="MP-"
        + now.strftime("%y%m%d")
        + "-"
        + base64.b32encode(secrets.token_bytes(7)).decode().rstrip("="),
        status="unpaid",
        snapshot=copy.deepcopy(review.snapshot),
        financial_terms=copy.deepcopy(terms.terms),
        created_at=now,
        expires_at=min(expiry, review.expires_at),
    )
    db.add(order)
    db.flush()
    selected = {item["key"] for item in snapshot["items"]}
    cart.items = [
        item
        for item in cart.items
        if item["key"] not in selected or item["store_id"] != str(review.store_id)
    ]
    cart.revision += 1
    db.flush()
    return output(order)


def owned(db, ident, order_id, *, lock=False):
    checkout.buyer(db, ident)
    query = select(CheckoutOrder).where(
        CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == ident
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if not row:
        reject("Order unavailable", 404)
    return row


def read(db, ident, order_id):
    return output(owned(db, ident, order_id))


def cancel(db, ident, order_id):
    row = owned(db, ident, order_id, lock=True)
    if row.status == "unpaid":
        row.status = "expired" if row.expires_at <= utcnow() else "cancelled"
        db.flush()
    return output(row)


def listing(db, ident, *, page=1, state="all", query=""):
    checkout.buyer(db, ident)
    effective = case(
        (
            (CheckoutOrder.status == "unpaid") & (CheckoutOrder.expires_at <= utcnow()),
            "expired",
        ),
        else_=CheckoutOrder.status,
    )
    predicates = [CheckoutOrder.buyer_id == ident]
    if state != "all":
        predicates.append(effective == state)
    if query:
        escaped = (
            "%"
            + query.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            + "%"
        )
        predicates.append(
            or_(
                CheckoutOrder.reference.ilike(escaped),
                CheckoutOrder.snapshot["store_name"].astext.ilike(escaped),
                cast(CheckoutOrder.snapshot["items"], Text).ilike(escaped),
            )
        )
    count = db.scalar(
        select(func.count()).select_from(CheckoutOrder).where(*predicates)
    )
    rows = db.scalars(
        select(CheckoutOrder)
        .where(*predicates)
        .order_by(CheckoutOrder.created_at.desc(), CheckoutOrder.id.desc())
        .offset((page - 1) * 20)
        .limit(20)
    )
    return {
        "items": [output(row) for row in rows],
        "total": count,
        "page": page,
        "page_size": 20,
    }


def validate(db, ident, order_id):
    """Recheck frozen selections independently of the cart; never authorize money."""
    from types import SimpleNamespace
    from fastapi import HTTPException

    row = owned(db, ident, order_id, lock=True)
    now = utcnow()
    state = effective_status(row, now)
    result = {
        "status": "current",
        "checked_at": now,
        "payment_ready": False,
        "stock_secured": False,
        "message": "The saved selections and fulfilment terms still match. Payment remains unavailable.",
    }
    if state != "unpaid":
        return {
            **result,
            "status": state,
            "message": "This unpaid order is no longer active. Review new selections from your cart.",
        }
    review = db.get(CheckoutReview, row.review_id)
    body = PrepareCheckout.model_validate(review.request)
    # Cart removal is already committed. A buyer editing their remaining cart
    # must not change this order or prevent its independent availability check.
    selection = SimpleNamespace(
        revision=body.expected_revision,
        items=[
            {
                **{
                    key: item[key]
                    for key in [
                        "key",
                        "product_id",
                        "variant_id",
                        "unit_id",
                        "quantity",
                        "agreement_id",
                    ]
                },
                "store_id": str(row.store_id),
            }
            for item in row.snapshot["items"]
        ],
    )
    try:
        snapshot, _ = checkout.validate_selection(db, ident, body, selection, now)
    except HTTPException as error:
        if error.status_code not in {404, 409, 422}:
            raise
        return {**result, "status": "changed", "message": error.detail}
    if any(snapshot.get(key) != value for key, value in row.snapshot.items()):
        return {
            **result,
            "status": "changed",
            "message": "The product or fulfilment terms changed. Review new selections from your cart.",
        }
    return result
