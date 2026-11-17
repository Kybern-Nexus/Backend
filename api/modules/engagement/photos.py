"""Buyer photo follow-ups use the configured bounded, metadata-stripping media driver."""

import hashlib
from threading import BoundedSemaphore
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, func
from api.modules.media import service as media
from . import reviews, moderation
from .review_models import Review, ReviewPhoto, ReviewComment

processing = BoundedSemaphore(4)
MAX_PHOTOS = 3


def upload(db, user, review_id, command, raw):
    review = db.scalar(select(Review).where(Review.id == review_id).with_for_update())
    if not review or review.buyer_id != user.id:
        raise HTTPException(404, "Review unavailable")
    if not db.scalar(select(moderation.visible_expression(review.id))):
        raise HTTPException(409, "This review is currently hidden by moderation")
    fingerprint = hashlib.sha256(raw).hexdigest()
    old = db.scalar(
        select(ReviewComment).where(
            ReviewComment.actor_id == user.id,
            ReviewComment.client_id == command.client_id,
        )
    )
    if old:
        photo = db.scalar(select(ReviewPhoto).where(ReviewPhoto.comment_id == old.id))
        if (
            old.review_id != review.id
            or old.body != command.body
            or not photo
            or photo.source_sha256 != fingerprint
        ):
            raise HTTPException(409, "This photo request has already been used")
        return photo
    if (
        db.scalar(
            select(func.count())
            .select_from(ReviewPhoto)
            .where(ReviewPhoto.review_id == review.id)
        )
        >= MAX_PHOTOS
    ):
        raise HTTPException(409, "A review can have up to three photo follow-ups")
    if not processing.acquire(blocking=True, timeout=5.0):
        raise HTTPException(429, "Image processor busy", headers={"Retry-After": "2"})
    photo_id = uuid4()
    written = False
    try:
        variants = media.transform(raw)
        comment = reviews.comment(db, user, review.id, command)
        written = True
        media.put(photo_id, variants, namespace="reviews")
        photo = ReviewPhoto(
            id=photo_id,
            review_id=review.id,
            comment_id=comment.id,
            source_sha256=fingerprint,
        )
        db.add(photo)
        db.flush()
        return photo
    except Exception:
        if written:
            try:
                media.discard(photo_id, namespace="reviews")
            except Exception:
                pass
        raise
    finally:
        processing.release()


def public(db, photo_id, width):
    photo = db.get(ReviewPhoto, photo_id)
    if (
        not photo
        or not db.scalar(select(moderation.visible_expression(photo.review_id)))
        or not db.scalar(
            select(moderation.visible_expression(photo.review_id, photo.comment_id))
        )
    ):
        raise HTTPException(404, "Photo unavailable")
    review = db.get(Review, photo.review_id)
    from .reviews_http import visible_target

    visible_target(db, review.target_kind, review.target_id)
    try:
        return media.read(photo.id, width, namespace="reviews")
    except (FileNotFoundError, OSError):
        raise HTTPException(404, "Photo unavailable") from None
