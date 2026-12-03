"""Trusted snapshot loading and serialized, idempotent decision recording.

No arbitrary facts, claimed history, competitor prices or learned permissions are
accepted from callers. Those need dedicated verified source adapters, not chat.
"""

from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
from uuid import uuid4
from sqlalchemy import select
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.catalog.precision import line_amount
from api.modules.conversations import service as conversations
from api.modules.conversations.schemas import ReviewRequest
from .ledger_purchases import LOCAL_LEDGER_PURCHASES
from .models import DecisionRecord
from .engine import evaluate, Snapshot, Request, Memory, VERSION
from .context import store_history, public_comparables
from .purchases import PurchaseScope, PurchaseHistorySource, load_purchases
from api.infrastructure.jobs.models import utcnow
from . import comparisons
from .catalog_comparisons import LOCAL_COMPARISON


def public_record(row, neg):
    return {
        "decision_id": str(row.id),
        "negotiation_id": str(row.negotiation_id),
        "epoch": row.epoch,
        "controller_epoch_current": row.epoch == neg.epoch,
        "decision": row.public,
        "creates_offer": False,
        "creates_agreement": False,
    }


def decide(
    db,
    user,
    ident,
    body,
    *,
    purchase_source: PurchaseHistorySource = LOCAL_LEDGER_PURCHASES,
    comparison_source: comparisons.ComparisonSource = LOCAL_COMPARISON,
):
    neg, conv, store = conversations.negotiation(db, user, ident)
    if not conversations.participants.buyer(db, conv, user):
        conversations.reject("Only this buyer can submit a price request", 403)
    payload = body.model_dump(mode="json")
    existing = db.scalar(
        select(DecisionRecord).where(
            DecisionRecord.negotiation_id == neg.id,
            DecisionRecord.client_id == body.client_id,
        )
    )
    if existing:
        if existing.request != payload:
            conversations.reject(
                "Decision command already used for different content", 409
            )
        return public_record(existing, neg)
    conversations.guard_engine(
        db, neg, store, epoch=body.expected_epoch, policy_token=body.policy_token
    )
    # Match catalog mutation lock order, hold through snapshot evaluation/commit.
    product = db.scalar(
        select(CatalogProduct)
        .where(CatalogProduct.id == neg.product_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    variant = db.scalar(
        select(CatalogVariant)
        .where(CatalogVariant.id == neg.variant_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if not product or not variant or product.store_id != store.id:
        conversations.reject("Selection unavailable", 409)
    quote = catalog.quote(db, neg.product_id, neg.variant_id, neg.unit_id, neg.quantity)
    if body.bid_total_minor is not None and body.bid_total_minor > quote["total_minor"]:
        conversations.reject(
            "Your offer is above the listed total for this selection. Check the amount and quantity before submitting.",
            422,
        )
    base = Decimal(quote["base_quantity"])
    _, unit_floor = catalog.effective(product, variant)
    minimum = (
        line_amount(unit_floor, base, product.price_basis_quantity, minimum=True)
        if product.negotiable
        else None
    )
    rules, policy_token = conversations.effective(db, store.id, product.id)
    threshold = rules.large_order_minimum_base
    purchases = load_purchases(
        db, PurchaseScope(store.id, conversations.participants.account_id(db, conv.buyer_id) or conv.buyer_id), now=utcnow(), source=purchase_source
    )
    comparison = comparisons.load_comparison(
        db,
        comparisons.ComparisonScope(
            store.id, product.id, variant.id, base, product.currency
        ),
        now=utcnow(),
        source=comparison_source,
    )
    snapshot = Snapshot(
        quote["total_minor"],
        minimum,
        product.negotiable,
        scarce=variant.on_hand_base - variant.reserved_base <= base * 2,
        large_order_eligible=threshold is not None and base >= threshold,
        completed_purchases=purchases["completed_purchases"],
        comparable_total_minor=comparison["comparable_total_minor"],
    )
    material = {
        "snapshot": asdict(snapshot),
        "product_version": product.version,
        "variant_version": variant.version,
        "policy_token": policy_token,
        "engine": VERSION,
    }
    fingerprint = hashlib.sha256(
        json.dumps(material, sort_keys=True).encode()
    ).hexdigest()
    previous = db.scalar(
        select(DecisionRecord)
        .where(DecisionRecord.negotiation_id == neg.id)
        .order_by(DecisionRecord.epoch.desc())
        .limit(1)
    )
    published_continuation = False
    if previous and previous.fingerprint == fingerprint and previous.epoch != neg.epoch:
        from api.modules.offers.models import Offer

        # Publishing this exact decision advances the authority fence, but is
        # not a new seller instruction or a reason to forget buyer movement.
        # Every other epoch transition still invalidates this continuation.
        published_continuation = (
            db.scalar(
                select(Offer.id)
                .where(
                    Offer.negotiation_id == neg.id,
                    Offer.decision_id == previous.id,
                    Offer.issuer_kind == "pricepal",
                    Offer.issued_epoch == neg.epoch,
                )
                .limit(1)
            )
            is not None
        )
    memory = (
        Memory(**previous.memory)
        if previous
        and previous.fingerprint == fingerprint
        and (previous.epoch == neg.epoch or published_continuation)
        else Memory()
    )
    result = evaluate(
        snapshot,
        rules,
        Request(body.bid_total_minor, body.ready_if_approved, body.consent_to_wait),
        memory,
    )
    public = json.loads(json.dumps(asdict(result.public)))
    if public["action"] == "review_eligible":
        review = conversations.request_review(
            db,
            user,
            neg.id,
            ReviewRequest(expected_epoch=neg.epoch, consent_to_wait=True),
        )
        public["review_id"] = str(review.id)
        public["action"] = "seller_review_pending"
    else:
        conversations.bump(neg)
    row = DecisionRecord(
        id=uuid4(),
        negotiation_id=neg.id,
        client_id=body.client_id,
        epoch=neg.epoch,
        fingerprint=fingerprint,
        request=payload,
        memory=asdict(result.memory),
        public=public,
        audit={
            **asdict(result.audit),
            **material,
            "purchase_history": purchases,
            "verified_comparison": comparison,
            "quantity_eligibility": {
                "source": "merchant_product_policy_and_validated_selection",
                "selected_base_quantity": str(base),
                "base_unit": product.base_unit,
                "minimum_base_quantity": str(threshold)
                if threshold is not None
                else None,
                "eligible": snapshot.large_order_eligible,
            },
            "store_history": store_history(db, neg, store),
            "public_comparables": public_comparables(db, product, variant),
        },
    )
    db.add(row)
    db.flush()
    return public_record(row, neg)
