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
from .models import DecisionRecord
from .engine import evaluate, Snapshot, Request, Memory, VERSION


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


def decide(db, user, ident, body):
    neg, conv, store = conversations.negotiation(db, user, ident)
    if user.id != conv.buyer_id:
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
    base = Decimal(quote["base_quantity"])
    _, unit_floor = catalog.effective(product, variant)
    minimum = (
        line_amount(unit_floor, base, product.price_basis_quantity, minimum=True)
        if product.negotiable
        else None
    )
    snapshot = Snapshot(
        quote["total_minor"],
        minimum,
        product.negotiable,
        scarce=variant.on_hand_base - variant.reserved_base <= base * 2,
    )
    rules, policy_token = conversations.effective(db, store.id, product.id)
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
    memory = (
        Memory(**previous.memory)
        if previous
        and previous.fingerprint == fingerprint
        and previous.epoch == neg.epoch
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
        audit={**asdict(result.audit), **material},
    )
    db.add(row)
    db.flush()
    return public_record(row, neg)
