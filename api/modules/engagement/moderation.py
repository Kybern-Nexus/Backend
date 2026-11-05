"""Default-denied staff seam. Reports and low ratings never auto-hide feedback."""

from typing import Literal
from uuid import UUID
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from .review_models import Review, ReviewComment, ReviewModeration

AUTHORITY = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    command_id: UUID
    review_id: UUID
    comment_id: UUID | None = None
    staff_subject: str = Field(min_length=1, max_length=128)
    evidence_ref: str = Field(min_length=1, max_length=160)
    action: Literal["hide", "restore"]
    reason: Literal["personal_information", "spam", "threats", "abuse"]


def visible_expression(review_id, comment_id=None):
    query = select(ReviewModeration.action).where(
        ReviewModeration.review_id == review_id
    )
    query = (
        query.where(ReviewModeration.comment_id == comment_id)
        if comment_id is not None
        else query.where(ReviewModeration.comment_id.is_(None))
    )
    return (
        func.coalesce(
            query.order_by(ReviewModeration.sequence.desc())
            .limit(1)
            .correlate_except(ReviewModeration)
            .scalar_subquery(),
            "restore",
        )
        != "hide"
    )


def apply(db, decision, *, authority=None):
    authority = authority if authority is not None else AUTHORITY
    if authority is None or authority.verify(db, decision) is not True:
        raise HTTPException(403, "Verified privileged moderation authority is required")
    review = db.scalar(
        select(Review).where(Review.id == decision.review_id).with_for_update()
    )
    if not review:
        raise HTTPException(404, "Review unavailable")
    if authority.verify(db, decision) is not True:
        raise HTTPException(403, "Moderation authorization changed")
    if decision.comment_id:
        comment = db.get(ReviewComment, decision.comment_id)
        if not comment or comment.review_id != review.id:
            raise HTTPException(404, "Comment unavailable")
    old = db.scalar(
        select(ReviewModeration).where(
            ReviewModeration.command_id == decision.command_id
        )
    )
    if old:
        if all(getattr(old, k) == v for k, v in decision.model_dump().items()):
            return old
        raise HTTPException(409, "Moderation command has already been used")
    row = ReviewModeration(
        **decision.model_dump(),
        sequence=(
            db.scalar(
                select(func.coalesce(func.max(ReviewModeration.sequence), 0)).where(
                    ReviewModeration.review_id == review.id
                )
            )
            + 1
        ),
    )
    db.add(row)
    db.flush()
    return row
