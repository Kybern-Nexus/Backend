"""Short database-only review transaction. No orders, charges or stock holds."""

from datetime import timedelta
from math import ceil
from fastapi import HTTPException
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.catalog.precision import MAX_MONEY, text
from api.modules.media.service import trusted_gallery
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from .models import CheckoutReview
from . import fulfilment, allocation, financials, promotions
from .service import locked_cart, agreement_for, reject


def buyer(db, ident):
    user = db.scalar(
        select(User)
        .where(User.id == ident)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        not user
        or not user.is_active
        or not user.email_verified
        or user.deleted_at is not None
    ):
        reject("Sign in with an active verified account to review checkout", 403)
    return user


def output(row):
    return {
        "id": str(row.id),
        "snapshot": row.snapshot,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "status": "expired" if row.expires_at <= utcnow() else "review",
        "payment_ready": False,
        "creates_order": False,
        "stock_secured": False,
    }


def read(db, ident, review_id):
    buyer(db, ident)
    row = db.scalar(
        select(CheckoutReview).where(
            CheckoutReview.id == review_id, CheckoutReview.buyer_id == ident
        )
    )
    if not row:
        reject("Checkout review unavailable", 404)
    return output(row)


def prepare(db, ident, body):
    buyer(db, ident)
    # Serializes both cart revisions and this buyer's command replays. Catalog
    # writers take Store -> Product -> Variant -> Unit locks in the same order.
    cart = locked_cart(db, ident)
    payload = body.model_dump(mode="json")
    if payload["fulfilment"] is None:
        payload.pop(
            "fulfilment"
        )  # Preserve pre-fulfilment command replay compatibility.
    if not payload["store_credit_minor"]:
        payload.pop("store_credit_minor")
    if not payload["apply_promotion"]:
        for key in (
            "apply_promotion",
            "expected_promotion_revision",
            "expected_discount_minor",
        ):
            payload.pop(key)
    existing = db.scalar(
        select(CheckoutReview).where(
            CheckoutReview.buyer_id == ident, CheckoutReview.client_id == body.client_id
        )
    )
    if existing:
        if existing.request != payload:
            reject("This checkout request changed. Review your cart and try again.")
        return output(existing)
    now = utcnow()
    active_expiries = list(
        db.scalars(
            select(CheckoutReview.expires_at)
            .where(CheckoutReview.buyer_id == ident, CheckoutReview.expires_at > now)
            .order_by(CheckoutReview.expires_at)
            .limit(settings.CHECKOUT_REVIEW_MAX_ACTIVE)
        )
    )
    if len(active_expiries) >= settings.CHECKOUT_REVIEW_MAX_ACTIVE:
        raise HTTPException(
            429,
            "Too many active checkout reviews. Wait before preparing another.",
            headers={
                "Retry-After": str(
                    max(1, ceil((active_expiries[0] - now).total_seconds()))
                ),
                "Cache-Control": "no-store, private",
            },
        )
    snapshot, expiry = validate_selection(db, ident, body, cart, now)
    row = CheckoutReview(
        buyer_id=ident,
        store_id=body.store_id,
        client_id=body.client_id,
        request=payload,
        created_at=now,
        expires_at=expiry,
        snapshot=snapshot,
    )
    db.add(row)
    db.flush()
    merchant_id = db.scalar(select(Store.owner_id).where(Store.id == body.store_id))
    financials.capture(db, row, merchant_id, at=now)
    return output(row)


def validate_selection(db, ident, body, cart, now, *, credit_order_id=None):
    """Shared live checks; never create a review, order, charge or stock hold."""
    from types import SimpleNamespace

    if cart.revision != body.expected_revision:
        reject("Your cart changed. Refresh and review it before checkout.")
    store_items = [i for i in cart.items if i["store_id"] == str(body.store_id)]
    expected_keys = {str(k) for k in body.expected_totals}
    store_keys = {i["key"] for i in store_items}
    if not expected_keys or not expected_keys.issubset(store_keys):
        reject("Review your selected items for this store before checkout.", 422)
    selected = [i for i in store_items if i["key"] in expected_keys]
    store = db.scalar(
        select(Store)
        .where(Store.id == body.store_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if not store:
        reject("Store unavailable", 404)
    if store.owner_id == ident:
        reject("You cannot purchase from your own store", 422)
    selected_cart = SimpleNamespace(revision=cart.revision, items=selected)
    fulfilment_terms = fulfilment.snapshot(
        db, store, body.fulfilment, buyer_id=ident, selection=selected_cart
    )
    for model, field in (
        (CatalogProduct, "product_id"),
        (CatalogVariant, "variant_id"),
        (CatalogUnit, "unit_id"),
    ):
        ids = sorted({UUID(i[field]) for i in selected}, key=str)
        list(
            db.scalars(
                select(model)
                .where(model.id.in_(ids))
                .order_by(model.id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        )
    from . import reservations

    credits = {}
    for saved in selected:
        vid = UUID(saved["variant_id"])
        credits[vid] = credits.get(vid, Decimal(0)) + reservations.credit(
            db,
            UUID(saved["agreement_id"]) if saved["agreement_id"] else None,
            ident,
            vid,
            now=now,
        )
    items, quantities = [], {}
    expiry = now + timedelta(seconds=settings.CHECKOUT_REVIEW_TTL_SECONDS)
    subtotal = 0
    for saved in selected:
        product_id, variant_id, unit_id = (
            UUID(saved[k]) for k in ("product_id", "variant_id", "unit_id")
        )
        quote = catalog.quote(
            db,
            product_id,
            variant_id,
            unit_id,
            Decimal(saved["quantity"]),
            reserved_credit=reservations.credit(
                db,
                UUID(saved["agreement_id"]) if saved["agreement_id"] else None,
                ident,
                variant_id,
                now=now,
            ),
        )
        product, variant, unit = (
            db.get(CatalogProduct, product_id),
            db.get(CatalogVariant, variant_id),
            db.get(CatalogUnit, unit_id),
        )
        if product.store_id != store.id:
            reject("This product is no longer offered by this store.")
        terms = None
        amount = quote["total_minor"]
        if saved["agreement_id"]:
            agreement = agreement_for(
                db,
                ident,
                UUID(saved["agreement_id"]),
                product_id,
                variant_id,
                unit_id,
                Decimal(saved["quantity"]),
            )
            terms, amount = agreement.terms, agreement.total_minor
            expiry = min(expiry, agreement.expires_at)
        if amount != body.expected_totals[UUID(saved["key"])]:
            reject("A price changed. Refresh your cart and review the current prices.")
        subtotal += amount
        if subtotal > MAX_MONEY:
            reject(
                "This checkout exceeds the supported amount. Reduce your selections."
            )
        quantities[variant_id] = quantities.get(variant_id, Decimal(0)) + Decimal(
            quote["base_quantity"]
        )
        if quantities[
            variant_id
        ] > variant.on_hand_base - variant.reserved_base + credits.get(
            variant_id, Decimal(0)
        ):
            if reservations.expire_for_variant(db, variant_id, now=now):
                db.refresh(variant)
        if quantities[
            variant_id
        ] > variant.on_hand_base - variant.reserved_base + credits.get(
            variant_id, Decimal(0)
        ):
            reject(
                "The combined quantity for a product is unavailable. Review your cart."
            )
        photos = trusted_gallery(db, product) if product else []
        items.append(
            {
                "key": saved["key"],
                "product_id": str(product_id),
                "variant_id": str(variant_id),
                "unit_id": str(unit_id),
                "product_name": terms["product_name"] if terms else product.name,
                "product_image_url": photos[0]["url"] if photos else None,
                "variant_name": terms["variant_name"]
                if terms
                else " · ".join(variant.attributes.values()) or "Standard",
                "unit_name": terms["unit_name"] if terms else unit.name,
                "quantity": saved["quantity"],
                "base_quantity": quote["base_quantity"],
                "total_minor": amount,
                "agreement_id": saved["agreement_id"],
                "terms": terms,
                "product_version": product.version,
                "variant_version": variant.version,
                "base_units_per_unit": text(unit.base_units_per_unit),
            }
        )
    before_discount = subtotal
    applied = None
    if body.apply_promotion:
        promotion = promotions.preview(db, store, items, at=now, lock=True)
        if (
            not promotion
            or promotion["status"] != "review_only"
            or promotion["revision"] != body.expected_promotion_revision
            or promotion["discount_minor"] != body.expected_discount_minor
        ):
            reject(
                "This promotion changed or cannot apply. Refresh your cart and review it again."
            )
        applied = {key: value for key, value in promotion.items() if key != "discounts"}
        for item in items:
            item["agreed_total_minor"] = item["total_minor"]
            item["discount_minor"] = promotion["discounts"][item["key"]]
            item["total_minor"] -= item["discount_minor"]
        subtotal = promotion["paid_merchandise_minor"]
        if promotion["ends_at"]:
            from datetime import datetime

            expiry = min(expiry, datetime.fromisoformat(promotion["ends_at"]))
    fee = fulfilment_terms["fee_minor"]
    known_total = subtotal + fee if fee is not None else None
    if known_total is not None and known_total > MAX_MONEY:
        reject("Items and fulfilment exceed the supported amount.")
    from .return_policy import snapshot as return_policy_snapshot
    snapshot = {
        "return_policy": return_policy_snapshot(db, store.id),
        "store_name": store.store_name,
        "currency": "NGN",
        "cart_revision": cart.revision,
        "items": items,
        "merchandise_subtotal_minor": subtotal,
        "merchandise_before_discount_minor": before_discount,
        "promotion": applied,
        "fulfilment_status": fulfilment_terms["status"],
        "fulfilment": fulfilment_terms,
        "fulfilment_fee_minor": fee,
        "known_total_minor": known_total,
        "payable_total_minor": None,
    }
    # Review metadata only: no payable total, hold or refund authority. Unknown
    # fees stay unknown; pickup fees are not silently treated as delivery.
    snapshot["delivery_allocation"] = (
        {
            "policy": allocation.DELIVERY_POLICY,
            "items": allocation.allocate_delivery(
                fee,
                {
                    item["key"]: item.get("agreed_total_minor", item["total_minor"])
                    for item in items
                },
            ),
        }
        if fulfilment_terms["method"] == "delivery" and fee is not None
        else None
    )
    from . import store_credit
    store_credit.apply_review(db, ident, body, snapshot, order_id=credit_order_id)
    return snapshot, expiry


def revalidate(db, ident, review_id):
    """Point-in-time comparison, never payment authority or a reservation."""
    from .schemas import PrepareCheckout

    buyer(db, ident)
    row = db.scalar(
        select(CheckoutReview).where(
            CheckoutReview.id == review_id, CheckoutReview.buyer_id == ident
        )
    )
    if not row:
        reject("Checkout review unavailable", 404)
    now = utcnow()
    result = {
        "checked_at": now,
        "status": "current",
        "message": "Prices, availability and selected terms still match this review.",
        "payment_ready": False,
        "creates_order": False,
        "stock_secured": False,
        "outstanding": ["financial_allocation", "payment_integration"],
    }
    if row.expires_at <= now:
        return {
            **result,
            "status": "expired",
            "message": "This review has expired. Prepare a new review from your cart.",
        }
    cart = locked_cart(db, ident)
    try:
        snapshot, _ = validate_selection(
            db, ident, PrepareCheckout.model_validate(row.request), cart, now
        )
    except HTTPException as error:
        if error.status_code not in {404, 409, 422}:
            raise
        return {**result, "status": "changed", "message": error.detail}
    # Older snapshots remain readable; only fields they recorded are compared.
    if any(snapshot.get(key) != value for key, value in row.snapshot.items()):
        return {
            **result,
            "status": "changed",
            "message": "The selected product or fulfilment terms changed. Prepare a new review from your cart.",
        }
    if snapshot["fulfilment_status"] != "confirmed":
        result["outstanding"].append("fulfilment_confirmation")
    return result
