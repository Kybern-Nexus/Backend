"""Bounded named attention previews with whole-store counts and canonical clocks."""

from datetime import timedelta
from sqlalchemy import select, func, cast, DateTime, case
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import OrderFulfilment, LifecycleEvent
from api.modules.commerce.shipment_lifecycle import snapshot
from api.modules.conversations.models import (
    Conversation,
    NegotiationSession,
    SellerReview,
)
from api.modules.catalog.models import CatalogProduct
from api.modules.offers.models import Agreement
from api.v1.app.user.models.user_model import User
from api.modules.conversations.models import ConversationParticipant


def summary(db, store, *, now, goods, handed):
    def event(kind):
        return (
            select(LifecycleEvent.id)
            .where(
                LifecycleEvent.order_id == CheckoutOrder.id,
                LifecycleEvent.kind == kind,
            )
            .correlate(CheckoutOrder)
            .exists()
        )

    # Both notice and accepted extensions replace the effective clock, in sequence.
    changed_due = (
        select(
            case(
                (
                    LifecycleEvent.kind == "notice",
                    LifecycleEvent.occurred_at + timedelta(days=7),
                ),
                else_=cast(
                    LifecycleEvent.data["until"].astext, DateTime(timezone=True)
                ),
            )
        )
        .where(
            LifecycleEvent.order_id == CheckoutOrder.id,
            LifecycleEvent.kind.in_(["notice", "extension_accepted"]),
        )
        .order_by(LifecycleEvent.sequence.desc())
        .limit(1)
        .correlate(CheckoutOrder)
        .scalar_subquery()
    )
    due = func.coalesce(changed_due, OrderFulfilment.action_due_at)
    notice = event("notice")
    conditions = (
        CheckoutOrder.store_id == store.id,
        CheckoutOrder.status == "paid",
        goods,
        ~handed,
        ~event("cancel_requested"),
        notice | (~event("ready") & (OrderFulfilment.state != "dispatched")),
    )
    base = (
        select(CheckoutOrder, OrderFulfilment)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(*conditions)
    )
    overdue = db.scalar(
        select(func.count())
        .select_from(CheckoutOrder)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(*conditions, due <= now)
    )
    previews = []
    for order, physical in db.execute(base.order_by(due, CheckoutOrder.id).limit(5)):
        clock = snapshot(db, order, physical, now=now)
        previews.append(
            {
                "order_id": str(order.id),
                "reference": order.reference,
                "kind": "collection"
                if clock["collection_deadline"]
                else ("ready" if physical.method == "pickup" else "dispatch"),
                "due_at": clock["effective_due_at"],
                "overdue": clock["deadline_missed"],
                "waiting_for_buyer": clock["buyer_decision_required"],
            }
        )
    reviews = db.execute(
        select(
            Conversation.id.label("conversation_id"),
            CatalogProduct.name,
            User.first_name,
            User.last_name,
            SellerReview.created_at,
        )
        .select_from(SellerReview)
        .join(NegotiationSession, NegotiationSession.id == SellerReview.negotiation_id)
        .join(Conversation, Conversation.id == NegotiationSession.conversation_id)
        .join(CatalogProduct, CatalogProduct.id == NegotiationSession.product_id)
        .join(
            ConversationParticipant, ConversationParticipant.id == Conversation.buyer_id
        )
        .outerjoin(User, User.id == ConversationParticipant.user_id)
        .where(Conversation.store_id == store.id, SellerReview.state == "pending")
        .order_by(SellerReview.created_at, SellerReview.id)
        .limit(5)
    )
    accepted = db.scalar(
        select(func.count())
        .select_from(Agreement)
        .join(NegotiationSession, NegotiationSession.id == Agreement.negotiation_id)
        .join(Conversation, Conversation.id == NegotiationSession.conversation_id)
        .where(
            Conversation.store_id == store.id,
            Agreement.created_at >= now - timedelta(days=7),
            Agreement.created_at < now,
        )
    )
    return {
        "overdue_count": overdue,
        "deadlines": previews,
        "seller_reviews": [
            {
                "conversation_id": str(r.conversation_id),
                "product_name": r.name,
                "buyer_name": f"{r.first_name or ''} {r.last_name or ''}".strip()
                or "Guest customer",
                "requested_at": r.created_at,
            }
            for r in reviews
        ],
        "accepted_deals_last_7_days": accepted,
    }
