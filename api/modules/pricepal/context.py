"""Bounded server-owned context; no chat extraction or inferred purchases.

An authorized price is not an accepted offer or a paid sale. Store history stays
within the buyer/store relationship; comparable observations use public columns.
"""

from datetime import timedelta
from sqlalchemy import select
from api.infrastructure.jobs.models import utcnow
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.conversations.service import reject
from api.modules.conversations import participants
from .models import DecisionRecord


def store_history(db, negotiation, store, *, now=None):
    now = now or utcnow()
    conversation = db.get(Conversation, negotiation.conversation_id)
    if not conversation or conversation.store_id != store.id:
        reject("Context scope changed", 409)
    rows = list(
        db.execute(
            select(DecisionRecord, NegotiationSession)
            .join(
                NegotiationSession,
                NegotiationSession.id == DecisionRecord.negotiation_id,
            )
            .where(
                NegotiationSession.conversation_id.in_(participants.group(db, conversation)),
                NegotiationSession.id != negotiation.id,
                DecisionRecord.created_at >= now - timedelta(days=90),
                DecisionRecord.created_at <= now,
            )
            .order_by(DecisionRecord.created_at.desc(), DecisionRecord.id.desc())
            .limit(51)
        )
    )
    samples = [
        {
            "decision_id": str(row.id),
            "negotiation_id": str(selection.id),
            "product_id": str(selection.product_id),
            "variant_id": str(selection.variant_id),
            "unit_id": str(selection.unit_id),
            "quantity": str(selection.quantity),
            "recorded_at": row.created_at.isoformat(),
            "bid_total_minor": row.request.get("bid_total_minor"),
            "action": row.public["action"],
            "proposed_total_minor": row.public["total_minor"],
        }
        for row, selection in rows[:50]
    ]
    return {
        "version": "store-history-v1",
        "store_id": str(store.id),
        "buyer_id": str(conversation.buyer_id),
        "conversation_id": str(conversation.id),
        "window_days": 90,
        "sample_limit": 50,
        "truncated": len(rows) > 50,
        "samples": samples,
        "completed_purchases": None,
        "purchase_history_available": False,
    }


def public_comparables(db, product, variant, *, now=None):
    """Observe live public listings, never another merchant's private price.

    Exact catalog matches are candidates, not proof of equivalent delivered goods.
    No network calls, client-supplied URLs, inferred condition or delivery terms.
    """
    from sqlalchemy import func
    from api.modules.catalog.models import CatalogProduct as P, CatalogVariant as V
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    now = now or utcnow()
    # Select only public columns; do not hydrate competitor product/variant models.
    rows = list(
        db.execute(
            select(
                P.id.label("product_id"),
                P.store_id,
                V.id.label("variant_id"),
                P.version.label("product_version"),
                V.version.label("variant_version"),
                func.coalesce(V.asking_price_minor, P.asking_price_minor).label(
                    "price"
                ),
            )
            .join(V, V.product_id == P.id)
            .join(Store, Store.id == P.store_id)
            .where(
                P.store_id != product.store_id,
                P.state == "published",
                V.active.is_(True),
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
                Store.accepting_orders.is_(True),
                V.on_hand_base > V.reserved_base,
                P.name == product.name,
                P.category == product.category,
                P.attributes == product.attributes,
                V.attributes == variant.attributes,
                P.currency == product.currency,
                P.quantity_kind == product.quantity_kind,
                P.base_unit == product.base_unit,
                P.price_basis_quantity == product.price_basis_quantity,
            )
            .order_by(P.id, V.id)
            .limit(21)
        )
    )
    return {
        "version": "public-comparables-v1",
        "source": "authoritative_public_catalog",
        "observed_at": now.isoformat(),
        "currency": product.currency,
        "base_unit": product.base_unit,
        "price_basis_quantity": str(product.price_basis_quantity),
        "sample_limit": 20,
        "truncated": len(rows) > 20,
        "pricing_eligible": False,
        "missing_verification": [
            "product_identity",
            "condition",
            "delivery_terms",
            "selected_quantity_eligibility",
        ],
        "samples": [
            {
                "product_id": str(row.product_id),
                "store_id": str(row.store_id),
                "variant_id": str(row.variant_id),
                "product_version": row.product_version,
                "variant_version": row.variant_version,
                "asking_price_minor": row.price,
            }
            for row in rows[:20]
        ],
    }
