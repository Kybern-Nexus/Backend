"""Seller-review updates carry references only and never grant deal authority."""

from uuid import UUID, uuid5

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent
from api.modules.conversations.models import (
    Conversation,
    NegotiationSession,
    SellerReview,
)
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User

STATES = {
    "notifications.seller_review_requested": "pending",
    "notifications.seller_review_approved": "approved",
    "notifications.seller_review_declined": "declined",
    "notifications.seller_review_withdrawn": "withdrawn",
    "notifications.seller_review_revoked": "revoked",
}


def publish(db, review):
    kind = next((kind for kind, state in STATES.items() if state == review.state), None)
    if not kind:
        raise ValueError("Unsupported seller review state")
    ident = uuid5(review.id, kind)
    existing = db.get(OutboxEvent, ident)
    return existing or jobs.enqueue(
        db,
        kind,
        {"review_id": review.id, "negotiation_id": review.negotiation_id},
        event_id=ident,
    )


def context(db, event, now):
    review = db.get(SellerReview, UUID(event.refs["review_id"]))
    neg = db.get(NegotiationSession, review.negotiation_id) if review else None
    conv = db.get(Conversation, neg.conversation_id) if neg else None
    store = db.get(Store, conv.store_id) if conv else None
    if (
        not store
        or store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
        or neg.state != "open"
        or str(neg.id) != event.refs.get("negotiation_id")
        or review.buyer_id != conv.buyer_id
        or review.state != STATES.get(event.event_type)
        or review.consented_at > now
    ):
        return None
    from api.modules.conversations.participants import active
    if not active(db, conv.buyer_id):
        return None
    user = db.get(User, store.owner_id)
    if not user or not user.is_active or user.deleted_at:
        return None
    if (
        review.state in {"approved", "declined", "revoked"}
        and review.decided_by != store.owner_id
    ):
        return None
    if review.state == "approved" and (
        not review.expires_at or review.expires_at <= now
    ):
        return None
    if review.state == "pending":
        recipients = [store.owner_id]
        title = "Seller review requested"
        body = "A buyer agreed to wait for your review. Open the store conversation to review the current request."
    elif review.state == "withdrawn":
        recipients = [store.owner_id]
        title = "Review request withdrawn"
        body = "A buyer withdrew a review request. Open the store conversation for its current status."
    else:
        recipients = [conv.buyer_id]
        title = "Seller review updated"
        body = "The seller updated your review request. Open the store conversation to review its current status. A notification does not accept a deal or secure stock."
    return recipients, title, body, f"/messages?conversation_id={conv.id}"
