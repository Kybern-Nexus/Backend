"""Serialized offers, fresh signed summaries and explicit one-agreement acceptance."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import hashlib
import json
import jwt
from sqlalchemy import select
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.catalog.precision import line_amount, text
from api.modules.conversations import service as conversations
from api.modules.conversations.models import SellerReview, NegotiationSession
from api.modules.pricepal.models import DecisionRecord
from api.v1.utils.config import settings
from .models import Offer, Agreement


def selection(db, neg, store):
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
    unit = db.scalar(
        select(CatalogUnit)
        .where(CatalogUnit.id == neg.unit_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if not product or not variant or not unit or product.store_id != store.id:
        conversations.reject("Selection unavailable", 409)
    quote = catalog.quote(db, neg.product_id, neg.variant_id, neg.unit_id, neg.quantity)
    rules, policy = conversations.effective(db, store.id, product.id)
    asking, minimum = catalog.effective(product, variant)
    facts = {
        "product_version": product.version,
        "name": product.name,
        "variant_attributes": variant.attributes,
        "asking": asking,
        "minimum": minimum,
        "negotiable": product.negotiable,
        "price_basis": text(product.price_basis_quantity),
        "unit": [
            str(unit.id),
            unit.name,
            text(unit.base_units_per_unit),
            text(unit.minimum_quantity),
            text(unit.increment),
        ],
        "base_quantity": quote["base_quantity"],
        "policy": policy,
    }
    fingerprint = hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()
    floor = (
        line_amount(
            minimum,
            Decimal(quote["base_quantity"]),
            product.price_basis_quantity,
            minimum=True,
        )
        if product.negotiable
        else quote["total_minor"]
    )
    return product, variant, unit, quote, rules, policy, fingerprint, floor


def agreement_dict(row, now, db=None):
    from api.modules.commerce.reservation_models import StockReservation

    hold = (
        db.scalar(
            select(StockReservation).where(StockReservation.agreement_id == row.id)
        )
        if db is not None
        else None
    )
    return {
        "id": str(row.id),
        "offer_id": str(row.offer_id),
        "negotiation_id": str(row.negotiation_id),
        "total_minor": row.total_minor,
        "terms": row.terms,
        "expires_at": row.expires_at,
        "status": "expired" if row.expires_at <= now else "accepted",
        "stock_secured": bool(
            hold and hold.state == "active" and hold.expires_at > now
        ),
        "reservation_expires_at": hold.expires_at if hold else None,
        "reservation_state": hold.state if hold else None,
        "creates_order": False,
    }


def offer_dict(row, status):
    return {
        "id": str(row.id),
        "negotiation_id": str(row.negotiation_id),
        "issuer": row.issuer_kind,
        "total_minor": row.total_minor,
        "terms": row.terms,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "status": status,
        "stock_secured": False,
    }


def approved_review(db, row, neg, conv, now):
    review = db.get(SellerReview, row.review_id)
    if (
        not review
        or review.negotiation_id != neg.id
        or review.buyer_id != conv.buyer_id
        or review.state != "approved"
        or not review.expires_at
        or review.expires_at <= row.created_at
    ):
        conversations.reject("Seller approval is no longer available", 409)
    return review


def validate(db, row, neg, conv, store, now):
    if row.expires_at <= now:
        conversations.reject("This offer has expired. Request a new offer.", 409)
    if neg.state != "open":
        conversations.reject("This negotiation is closed", 409)
    *_, rules, policy, fingerprint, floor = selection(db, neg, store)
    if fingerprint != row.fingerprint:
        conversations.reject("Terms changed. Request an updated offer.", 409)
    if row.issuer_kind == "seller":
        if row.issuer_id != store.owner_id:
            conversations.reject("Seller authority changed", 409)
        if row.review_id:
            approved_review(db, row, neg, conv, now)
    elif not rules.automatic_sales or row.total_minor < floor:
        conversations.reject("Marts no longer has authority for this offer", 409)


def issue(db, user, ident, body, *, now=None):
    now = now or utcnow()
    neg, conv, store = conversations.negotiation(db, user, ident)
    issuer = user.id if user.id == store.owner_id else conv.buyer_id
    payload = body.model_dump(mode="json")
    existing = db.scalar(
        select(Offer).where(
            Offer.negotiation_id == neg.id, Offer.client_id == body.client_id
        )
    )
    if existing:
        if existing.request != payload or existing.issuer_id != issuer:
            conversations.reject("Offer command already used", 409)
        return offer_dict(existing, status(db, existing, neg, conv, store, now))
    conversations.expected(neg, body.expected_epoch)
    product, variant, unit, quote, rules, policy, fingerprint, floor = selection(
        db, neg, store
    )
    review = None
    if body.decision_id:
        if not conversations.participants.buyer(db, conv, user):
            conversations.reject("Only this buyer can request a Marts offer", 403)
        conversations.guard_engine(
            db, neg, store, epoch=body.expected_epoch, policy_token=policy
        )
        decision = db.get(DecisionRecord, body.decision_id)
        if (
            not decision
            or decision.negotiation_id != neg.id
            or decision.epoch != neg.epoch
            or decision.audit["policy_token"] != policy
            or decision.audit["product_version"] != product.version
            or decision.audit["variant_version"] != variant.version
            or decision.public["action"]
            not in {"counter", "price_authorized", "ask_readiness", "ask_wait"}
        ):
            conversations.reject("Pricing decision changed; request a fresh offer", 409)
        total = decision.public["total_minor"]
        if total < floor or total > quote["total_minor"]:
            conversations.reject("Price is outside current authority", 409)
        kind, conditions = "pricepal", ""
    elif body.review_id:
        if user.id != store.owner_id:
            conversations.reject("Seller confirmation required", 403)
        review = db.get(SellerReview, body.review_id)
        if (
            not review
            or review.negotiation_id != neg.id
            or review.buyer_id != conv.buyer_id
            or review.state != "approved"
            or not review.expires_at
            or review.expires_at <= now
        ):
            conversations.reject("Seller approval is unavailable", 409)
        total, kind, conditions = (
            review.approved_total_minor,
            "seller",
            review.conditions or "",
        )
        if total > quote["total_minor"]:
            conversations.reject(
                "Approval exceeds the current listed total; update the approval", 409
            )
    else:
        if user.id != store.owner_id:
            conversations.reject("Seller confirmation required", 403)
        total, kind, conditions = body.seller_total_minor, "seller", body.conditions
        if total > quote["total_minor"]:
            conversations.reject("Seller offer exceeds the current listed total", 409)
    if kind == "seller":
        neg.last_seller_activity = now
        if neg.controller != "manual":
            neg.controller = "seller"
    conversations.bump(neg)
    if kind == "seller":
        conversations.timer(db, neg, store, now)
    row = Offer(
        id=uuid4(),
        negotiation_id=neg.id,
        client_id=body.client_id,
        issuer_id=issuer,
        issuer_kind=kind,
        decision_id=body.decision_id,
        review_id=body.review_id,
        request=payload,
        total_minor=total,
        fingerprint=fingerprint,
        issued_epoch=neg.epoch,
        created_at=now,
        expires_at=now + timedelta(hours=24),
        terms={
            "product_name": product.name,
            "variant_name": " · ".join(variant.attributes.values()) or "Standard",
            "quantity": text(neg.quantity),
            "unit_name": unit.name,
            "base_quantity": quote["base_quantity"],
            "base_unit": product.base_unit,
            "currency": quote["currency"],
            "conditions": conditions,
            "delivery_status": "unresolved",
            "delivery_note": "Delivery or pickup and any charges must be confirmed before payment.",
            "stock_policy": rules.stock_policy,
            "reservation_minutes": rules.reservation_minutes,
        },
    )
    db.add(row)
    db.flush()
    from api.modules.notifications.events import publish

    publish(db, "notifications.offer_issued", row.id, neg.id)
    return offer_dict(row, "active")


def status(db, row, neg, conv, store, now):
    if db.scalar(select(Agreement.id).where(Agreement.offer_id == row.id)):
        return "accepted"
    if row.expires_at <= now:
        return "expired"
    from fastapi import HTTPException

    try:
        validate(db, row, neg, conv, store, now)
    except HTTPException:
        return "unavailable"
    return "active"


def listing(db, user, ident, *, now=None, page=1):
    now = now or utcnow()
    neg = db.get(NegotiationSession, ident)
    if not neg:
        conversations.reject("Negotiation not found")
    # History remains available to participants even after the store closes.
    # Summaries and acceptance still reacquire the full active-store write fence.
    conv, store = conversations.access(
        db, user, neg.conversation_id, not_found="Negotiation not found"
    )
    rows = list(
        db.scalars(
            select(Offer)
            .where(Offer.negotiation_id == neg.id)
            .order_by(Offer.created_at.desc(), Offer.id)
            .offset((page - 1) * 20)
            .limit(21)
        )
    )
    agreement = db.scalar(select(Agreement).where(Agreement.negotiation_id == neg.id))
    return {
        "items": [
            offer_dict(r, status(db, r, neg, conv, store, now)) for r in rows[:20]
        ],
        "agreement": agreement_dict(agreement, now, db) if agreement else None,
        "epoch": neg.epoch,
        "page": page,
        "has_more": len(rows) > 20,
    }


def get_offer(db, user, ident):
    row = db.get(Offer, ident)
    if not row:
        conversations.reject("Offer not found")
    neg, conv, store = conversations.negotiation(
        db, user, row.negotiation_id, not_found="Offer not found"
    )
    return row, neg, conv, store


def summary(db, user, ident, *, now=None):
    if conversations.participants.account_id(db, user.id) != user.id:
        conversations.reject("Sign in to review and accept this deal", 401)
    now = now or utcnow()
    row, neg, conv, store = get_offer(db, user, ident)
    if not conversations.participants.buyer(db, conv, user):
        conversations.reject("Only this buyer can prepare the summary", 403)
    validate(db, row, neg, conv, store, now)
    token = jwt.encode(
        {
            "iss": "martsplaza-summary",
            "aud": "martsplaza.deal-summary",
            "offer": str(row.id),
            "buyer": str(user.id),
            "epoch": neg.epoch,
            "exp": int(min(row.expires_at, now + timedelta(minutes=5)).timestamp()),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm="HS256",
    )
    return {
        "offer": offer_dict(row, "active"),
        "summary_token": token,
        "agreement_created": False,
        "stock_secured": False,
    }


def accept(db, user, ident, body, *, now=None):
    if conversations.participants.account_id(db, user.id) != user.id:
        conversations.reject("Sign in to review and accept this deal", 401)
    now = now or utcnow()
    row, neg, conv, store = get_offer(db, user, ident)
    if not conversations.participants.buyer(db, conv, user):
        conversations.reject("Only this buyer can accept the summary", 403)
    try:
        payload = jwt.decode(
            body.summary_token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=["HS256"],
            issuer="martsplaza-summary",
            audience="martsplaza.deal-summary",
            options={"verify_exp": False},
        )
        if payload["offer"] != str(row.id) or payload["buyer"] != str(user.id):
            raise ValueError("Scope mismatch")
    except (jwt.PyJWTError, KeyError, ValueError):
        conversations.reject("Prepare a fresh deal summary", 409)
    existing = db.scalar(select(Agreement).where(Agreement.offer_id == row.id))
    if existing:
        return agreement_dict(existing, now, db)
    if (
        type(payload.get("exp")) is not int
        or payload["exp"] <= now.timestamp()
        or payload.get("epoch") != neg.epoch
    ):
        conversations.reject("Summary changed or expired; prepare a fresh summary", 409)
    if row.terms["stock_policy"] == "agreement_reservation":
        from api.modules.commerce.reservations import position

        position(db, neg.variant_id)
    validate(db, row, neg, conv, store, now)
    if db.scalar(select(Agreement.id).where(Agreement.negotiation_id == neg.id)):
        conversations.reject("A deal has already been accepted for this selection", 409)
    agreement = Agreement(
        id=uuid4(),
        offer_id=row.id,
        negotiation_id=neg.id,
        buyer_id=user.id,
        total_minor=row.total_minor,
        terms=row.terms,
        created_at=now,
        expires_at=row.expires_at,
    )
    db.add(agreement)
    pending = db.scalars(
        select(SellerReview)
        .where(SellerReview.negotiation_id == neg.id, SellerReview.state == "pending")
        .with_for_update()
    )
    for review in pending:
        review.state = "withdrawn"
    neg.state = "closed"
    conversations.bump(neg)
    if neg.deadline_id:
        from api.infrastructure.jobs.service import cancel_deadline

        cancel_deadline(db, neg.deadline_id)
        neg.deadline_id = None
    db.flush()
    if agreement.terms["stock_policy"] == "agreement_reservation":
        from api.modules.commerce.reservations import reserve_agreement

        reserve_agreement(db, agreement.id, now=now)
    from api.modules.notifications.events import publish

    publish(db, "notifications.agreement_accepted", agreement.id, neg.id)
    return agreement_dict(agreement, now, db)
