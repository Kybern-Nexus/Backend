"""Public review DTOs contain neither purchase references nor private identities."""

from typing import Literal
from uuid import UUID
from fastapi import (
    APIRouter,
    Depends,
    Query,
    Response,
    HTTPException,
    UploadFile,
    File,
    Form,
)
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import PRIVATE, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.v1.database.db import get_db
from . import reviews, moderation
from .http import product
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .review_models import Review, ReviewComment, ReviewPhoto

router = APIRouter(prefix="/api/v1/reviews", tags=["Verified purchase reviews"])
write_limit = BrowserRateLimit(times=20, minutes=1)
Target = Literal["product", "store"]


def dto(row):
    return {
        "id": str(row.id),
        "target_kind": row.target_kind,
        "rating": row.rating,
        "body": row.body,
        "created_at": row.created_at,
        "author": "Verified buyer",
        "verified_purchase": True,
    }


def visible_target(db, kind, target_id):
    if kind == "product":
        product(db, target_id)
    else:
        store = db.get(Store, target_id)
        if not store or store.deleted_at or store.store_status != StoreStatus.ACTIVE:
            raise HTTPException(404, "Store unavailable")


@router.get("/{kind}/{target_id}")
def listing(
    kind: Target,
    target_id: UUID,
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    visible_target(db, kind, target_id)
    query = select(Review).where(
        Review.target_kind == kind,
        Review.target_id == target_id,
        moderation.visible_expression(Review.id),
    )
    rows = list(
        db.scalars(
            query.order_by(Review.created_at.desc(), Review.id)
            .offset((page - 1) * size)
            .limit(size)
        )
    )
    total, average = db.execute(
        select(func.count(), func.avg(Review.rating)).where(
            Review.target_kind == kind,
            Review.target_id == target_id,
            moderation.visible_expression(Review.id),
        )
    ).one()
    return {
        "items": [dto(r) for r in rows],
        "count": total,
        "average_rating": float(average) if average is not None else None,
        "page": page,
    }


@router.get("/threads/{review_id}/comments")
def comments(
    review_id: UUID,
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    review = db.get(Review, review_id)
    if not review or not db.scalar(select(moderation.visible_expression(review_id))):
        raise HTTPException(404, "Review unavailable")
    visible_target(db, review.target_kind, review.target_id)
    rows = db.scalars(
        select(ReviewComment)
        .where(
            ReviewComment.review_id == review_id,
            moderation.visible_expression(review_id, ReviewComment.id),
        )
        .order_by(ReviewComment.created_at, ReviewComment.id)
        .offset((page - 1) * size)
        .limit(size)
    )
    return {
        "items": [
            {
                "id": str(r.id),
                "author": "Merchant" if r.role == "merchant" else "Reviewing buyer",
                "body": r.body,
                "created_at": r.created_at,
                "photos": [
                    f"/api/v1/reviews/photos/{p.id}/768.webp"
                    for p in db.scalars(
                        select(ReviewPhoto).where(ReviewPhoto.comment_id == r.id)
                    )
                ],
            }
            for r in rows
        ],
        "page": page,
    }


@router.get("/purchases/{order_id}/eligibility")
def eligibility(
    order_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    order, items = reviews.eligible(db, user, order_id)
    response.headers.update(PRIVATE)
    return {
        "store_id": str(order.store_id),
        "products": list(
            {
                i.terms["selection"]["product_id"]: {
                    "id": i.terms["selection"]["product_id"],
                    "name": i.terms["selection"]["product_name"],
                }
                for i in items
            }.values()
        ),
        "reviews": [
            dict(dto(r), target_id=str(r.target_id))
            for r in db.scalars(select(Review).where(Review.order_id == order.id))
        ],
    }


@router.post(
    "/purchases/{order_id}/{kind}/{target_id}", dependencies=[Depends(write_limit)]
)
def create(
    order_id: UUID,
    kind: Target,
    target_id: UUID,
    body: reviews.Feedback,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    row = reviews.create(db, user, order_id, kind, target_id, body)
    result = dto(row)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/threads/{review_id}/comments", dependencies=[Depends(write_limit)])
def comment(
    review_id: UUID,
    body: reviews.Comment,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    row = reviews.comment(db, user, review_id, body)
    result = {
        "id": str(row.id),
        "body": row.body,
        "author": "Merchant" if row.role == "merchant" else "Reviewing buyer",
    }
    db.commit()
    response.headers.update(PRIVATE)
    return result


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["personal_information", "abuse", "spam", "other"]


@router.post("/threads/{review_id}/reports", dependencies=[Depends(write_limit)])
def report(
    review_id: UUID,
    body: Report,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    reviews.report(db, user, review_id, body.reason)
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "recorded": True,
        "message": "Your report is recorded. Reporting does not change the original review.",
    }


@router.get("/threads/{review_id}/me")
def participant(
    review_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    review = db.get(Review, review_id)
    if not review:
        raise HTTPException(404, "Review unavailable")
    store = db.get(Store, review.store_id)
    visible = bool(db.scalar(select(moderation.visible_expression(review.id))))
    response.headers.update(PRIVATE)
    return {
        "hidden": not visible,
        "can_add_photo": visible and user.id == review.buyer_id,
        "can_comment": visible
        and (
            user.id == review.buyer_id
            or bool(store and not store.deleted_at and store.owner_id == user.id)
        ),
    }


@router.post("/threads/{review_id}/photos", dependencies=[Depends(write_limit)])
def upload_photo(
    review_id: UUID,
    response: Response,
    file: UploadFile = File(...),
    client_id: UUID = Form(...),
    caption: str = Form(..., min_length=1, max_length=2000),
    acknowledged: bool = Form(...),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from . import photos
    from api.v1.utils.config import settings
    from pydantic import ValidationError

    try:
        if not acknowledged:
            raise HTTPException(
                422, "Confirm that this photo and caption will be public"
            )
        try:
            command = reviews.Comment(client_id=client_id, body=caption)
        except ValidationError:
            raise HTTPException(
                422, "Use a caption without personal contact or bank details"
            ) from None
        raw = file.file.read(settings.MEDIA_MAX_BYTES + 1)
        row = photos.upload(db, user, review_id, command, raw)
        result = {"id": str(row.id), "url": f"/api/v1/reviews/photos/{row.id}/768.webp"}
        db.commit()
        response.headers.update(PRIVATE)
        return result
    finally:
        file.file.close()


@router.get("/photos/{photo_id}/{width}.webp")
def read_photo(photo_id: UUID, width: int, db: Session = Depends(get_db)):
    from . import photos

    return Response(
        photos.public(db, photo_id, width),
        media_type="image/webp",
        headers=dict(
            PRIVATE,
            **{
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'",
            },
        ),
    )
