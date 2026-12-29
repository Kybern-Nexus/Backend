"""Purchase eligibility is independent of disputes, ratings and fund release."""

import re
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.modules.commerce.fulfilment_scope import plan
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.receipts import receipt_evidence
from api.v1.app.store.models.store_model import Store

from .review_models import Review, ReviewComment, ReviewReport


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int = Field(ge=1, le=5, strict=True)
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def safe_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Write your feedback before submitting")
        if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\+?\d[\s()-]*){10,}", value):
            raise ValueError(
                "Remove email addresses, phone or account numbers from public feedback"
            )
        return value


class Comment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    body: str = Field(min_length=1, max_length=2000)
    _safe = field_validator("body")(Feedback.safe_text.__func__)


def eligible(db, user, order_id):
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == user.id)
        .with_for_update()
    )
    if not order:
        raise HTTPException(404, "Purchase unavailable")
    if not receipt_evidence(db, order.id):
        raise HTTPException(
            409,
            "Verified delivery or pickup is required before reviewing this purchase",
        )
    quantities = plan(db, order)["item_quantities"]
    items = [
        i
        for i in db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id))
        if Decimal(quantities.get(str(i.id), "0")) > 0
    ]
    if not items:
        raise HTTPException(409, "No verified received items are available to review")
    return order, items


def create(db, user, order_id, kind, target, body):
    order, items = eligible(db, user, order_id)
    if kind == "store":
        if target != order.store_id:
            raise HTTPException(404, "Store unavailable for this purchase")
    elif kind == "product":
        if not any(i.terms["selection"]["product_id"] == str(target) for i in items):
            raise HTTPException(404, "Product unavailable for this purchase")
    else:
        raise HTTPException(422, "Invalid review target")
    old = db.scalar(
        select(Review).where(
            Review.order_id == order.id,
            Review.target_kind == kind,
            Review.target_id == target,
        )
    )
    if old:
        if old.rating == body.rating and old.body == body.body:
            return old
        raise HTTPException(
            409, "Your original review is preserved. Add a follow-up instead."
        )
    row = Review(
        order_id=order.id,
        buyer_id=user.id,
        store_id=order.store_id,
        product_id=target if kind == "product" else None,
        target_kind=kind,
        target_id=target,
        rating=body.rating,
        body=body.body,
    )
    db.add(row)
    db.flush()
    return row


def comment(db, user, review_id, body):
    review = db.scalar(select(Review).where(Review.id == review_id).with_for_update())
    if not review:
        raise HTTPException(404, "Review unavailable")
    from . import moderation

    if not db.scalar(select(moderation.visible_expression(review.id))):
        raise HTTPException(409, "This review is currently hidden by moderation")
    store = db.get(Store, review.store_id)
    role = (
        "buyer"
        if user.id == review.buyer_id
        else "merchant"
        if store and store.owner_id == user.id and not store.deleted_at
        else None
    )
    if not role:
        raise HTTPException(
            403, "Only the reviewing buyer and this merchant can add to this thread"
        )
    old = db.scalar(
        select(ReviewComment).where(
            ReviewComment.actor_id == user.id, ReviewComment.client_id == body.client_id
        )
    )
    if old:
        if old.review_id == review.id and old.body == body.body:
            return old
        raise HTTPException(409, "This comment request has already been used")
    # Serialize retries from the same participant without replacing prior text.
    from api.v1.app.user.models.user_model import User

    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    old = db.scalar(
        select(ReviewComment).where(
            ReviewComment.actor_id == user.id, ReviewComment.client_id == body.client_id
        )
    )
    if old:
        if old.review_id == review.id and old.body == body.body:
            return old
        raise HTTPException(409, "This comment request has already been used")
    row = ReviewComment(
        review_id=review.id,
        actor_id=user.id,
        role=role,
        client_id=body.client_id,
        body=body.body,
    )
    db.add(row)
    db.flush()
    return row


def report(db, user, review_id, reason):
    if not db.get(Review, review_id):
        raise HTTPException(404, "Review unavailable")
    db.execute(
        insert(ReviewReport)
        .values(review_id=review_id, actor_id=user.id, reason=reason)
        .on_conflict_do_nothing()
    )
    from api.modules.support.work import ensure_item

    ensure_item(db, review_id=review_id)
