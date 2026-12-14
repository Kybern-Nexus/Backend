"""Reference-only events; canonical records determine recipients and safe copy."""

from datetime import timedelta
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.identity.models import BrowserSession
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.offers.models import Agreement, Offer
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.notifications.preferences import preferences
from api.v1.app.notifications.push import PushSubscription
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

from .models import EmailDelivery, PushDelivery
from .activity import SOURCE_EVENTS as ACTIVITY_EVENTS
from .seller_reviews import STATES as REVIEW_EVENTS
from .order_updates import EVENTS as ORDER_EVENTS
from . import payluk_claims

SOURCE_EVENTS = {
    "notifications.offer_issued",
    "notifications.agreement_accepted",
    "notifications.receipt_reminder",
    payluk_claims.EVENT,
    *REVIEW_EVENTS,
    *ORDER_EVENTS,
    *ACTIVITY_EVENTS,
}


def publish(db, kind, ident, negotiation_id):
    if kind not in {"notifications.offer_issued", "notifications.agreement_accepted"}:
        raise ValueError("Unsupported notification event")
    key = "offer_id" if kind.endswith("offer_issued") else "agreement_id"
    return jobs.enqueue(db, kind, {key: ident, "negotiation_id": negotiation_id})


def _context(db, event, now):
    if event.event_type not in SOURCE_EVENTS:
        return None
    if event.event_type in ACTIVITY_EVENTS:
        from .activity import context as activity_context

        return activity_context(db, event, now)
    if event.event_type == payluk_claims.EVENT:
        return payluk_claims.context(db, event, now, settings)
    if event.event_type in ORDER_EVENTS:
        from .order_updates import context as order_context

        return order_context(db, event, now)
    if event.event_type in REVIEW_EVENTS:
        from .seller_reviews import context as review_context

        return review_context(db, event, now)
    if event.event_type == "notifications.receipt_reminder":
        from .reminders import context as receipt_context

        return receipt_context(db, event, now)
    offer_event = event.event_type == "notifications.offer_issued"
    row = db.get(
        Offer if offer_event else Agreement,
        UUID(event.refs["offer_id" if offer_event else "agreement_id"]),
    )
    neg = db.get(NegotiationSession, row.negotiation_id) if row else None
    conv = db.get(Conversation, neg.conversation_id) if neg else None
    store = db.get(Store, conv.store_id) if conv else None
    if not store or store.deleted_at or str(neg.id) != event.refs.get("negotiation_id"):
        return None
    if offer_event:
        if (
            row.expires_at <= now
            or neg.state != "open"
            or row.issued_epoch != neg.epoch
        ):
            return None
        from api.modules.offers.service import status

        if status(db, row, neg, conv, store, now) != "active":
            return None
        recipients = [conv.buyer_id]
        title, body = (
            "New offer to review",
            "There is an update to your store conversation. Open it to review the current offer.",
        )
    else:
        from api.modules.conversations.participants import account_id

        if row.buyer_id != (account_id(db, conv.buyer_id) or conv.buyer_id):
            return None
        recipients = list({conv.buyer_id, store.owner_id})
        title, body = (
            "Deal accepted",
            "A deal summary was accepted in your store conversation. Review the agreement for payment and stock-reservation details.",
        )
    return recipients, title, body, f"/messages?conversation_id={conv.id}"


def context(db, event, now):
    data = _context(db, event, now)
    if not data:
        return None
    from api.modules.conversations.participants import account_id

    original, title, body, href = data
    recipients = {}
    for ident in original:
        target = account_id(db, ident) or ident
        recipients[target] = href.get(ident) if isinstance(href, dict) else href
    return (
        list(recipients),
        title,
        body,
        (recipients if isinstance(href, dict) else href),
    )


def recipient(db, ident):
    user = db.get(User, ident)
    return user if user and user.is_active and user.deleted_at is None else None


def accept_event(db, event, *, now=None):
    now = now or utcnow()
    data = context(db, event, now)
    if not data:
        return
    recipients, title, body, href = data
    for ident in recipients:
        user = recipient(db, ident)
        if not user:
            continue
        choices = preferences(db, ident)
        if choices["in_app"]:
            db.execute(
                insert(Notification)
                .values(
                    id=uuid5(event.id, f"in_app:{ident}"),
                    user_id=ident,
                    title=title,
                    body=body,
                    type=(
                        "system"
                        if event.event_type == "notifications.support_assignment"
                        else "conversation"
                        if event.event_type
                        in {
                            "notifications.offer_expired",
                            "notifications.reservation_expired",
                        }
                        else "order"
                        if event.event_type in {"notifications.receipt_reminder", payluk_claims.EVENT}
                        or event.event_type in ORDER_EVENTS
                        or event.event_type in ACTIVITY_EVENTS
                        else "conversation"
                    ),
                    read=False,
                    href=href[ident] if isinstance(href, dict) else href,
                    created_at=now,
                )
                .on_conflict_do_nothing()
            )
        # One deterministic delivery per event/recipient, including suppression.
        delivery_id = uuid5(event.id, f"email:{ident}")
        state = "queued" if choices["email"] and user.email_verified else "suppressed"
        inserted = db.execute(
            insert(EmailDelivery)
            .values(
                id=delivery_id,
                event_id=event.id,
                user_id=ident,
                state=state,
                attempts=0,
                available_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing()
            .returning(EmailDelivery.id)
        ).scalar_one_or_none()
        if inserted and state == "queued":
            jobs.enqueue(db, "notifications.email", {"delivery_id": delivery_id})

        # Browser registration is the explicit push choice. The runner rechecks
        # deployment configuration and session eligibility before any send.
        for subscription in db.scalars(
            select(PushSubscription)
            .join(BrowserSession, BrowserSession.id == PushSubscription.session_id)
            .where(
                PushSubscription.user_id == ident,
                BrowserSession.user_id == ident,
                BrowserSession.revoked_at.is_(None),
                BrowserSession.expires_at > now,
                BrowserSession.idle_expires_at > now,
                PushSubscription.updated_at
                >= now - timedelta(days=settings.WEB_PUSH_SUBSCRIPTION_MAX_AGE_DAYS),
            )
        ):
            push_id = uuid5(event.id, f"push:{subscription.id}")
            inserted_push = db.execute(
                insert(PushDelivery)
                .values(
                    id=push_id,
                    event_id=event.id,
                    user_id=ident,
                    subscription_id=subscription.id,
                    state="queued",
                    attempts=0,
                    available_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing()
                .returning(PushDelivery.id)
            ).scalar_one_or_none()
            if inserted_push:
                jobs.enqueue(db, "notifications.push", {"delivery_id": push_id})
