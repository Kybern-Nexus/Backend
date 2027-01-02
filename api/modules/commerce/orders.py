"""Atomic one-store submission; provider funding and stock coordination stay gated."""

import base64
import copy
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from api.v1.utils.config import settings
from uuid import UUID
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func, case, or_, cast, Text
from api.infrastructure.jobs.models import utcnow
from . import checkout
from .models import CheckoutReview
from .financial_models import CheckoutFinancialTerms
from .order_models import CheckoutOrder
from .schemas import PrepareCheckout
from .service import locked_cart, reject


class Submit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


def effective_status(row, now=None):
    current_time = now or utcnow()
    if row.status in {"unpaid", "payment_pending"} and row.expires_at <= current_time:
        return "expired"
    return row.status


def _buyer_shipping_tracking(db, row):
    if not settings.SHIPPING_ENABLED or (row.snapshot.get("fulfilment") or {}).get("method") != "delivery":
        return []
    try:
        from api.modules.shipping import booking, service
        from api.modules.shipping.models import ShippingBooking

        scope = service.scope(settings)
        rows = list(
            db.scalars(
                select(ShippingBooking)
                .where(
                    ShippingBooking.order_id == row.id,
                    ShippingBooking.scope == scope,
                    ShippingBooking.state == "verified",
                )
                .order_by(ShippingBooking.created_at.asc(), ShippingBooking.id.asc())
            )
        )
        items = []
        for item in rows:
            info = booking.view(item, settings)
            items.append(
                {
                    "id": info["id"],
                    "courier_name": info.get("courier_name"),
                    "courier_status": info.get("courier_status"),
                    "shipment_status": info.get("shipment_status"),
                    "tracking_reference": info.get("tracking_reference"),
                    "tracking_url": info.get("tracking_url"),
                    "courier_phone": info.get("courier_phone"),
                    "courier_email": info.get("courier_email"),
                    "checked_at": info.get("checked_at"),
                }
            )
        return items
    except Exception:
        return []


def _buyer_local_dispatch(db, row):
    if not settings.SHIPPING_ENABLED or row.status != "paid":
        return None
    try:
        from api.modules.shipping import local_partners

        return local_partners.buyer_local_dispatch(db, row, settings)
    except Exception:
        return None


def output(row, *, db=None, prefetched=None):
    from . import reservations, shipments, receipts, disputes
    from .payment_models import PaymentAttempt, PaymentRecovery
    from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout

    if prefetched is not None:
        sandbox_claim = prefetched["sandbox_claims"].get(row.id)
        attempts = prefetched["attempts_by_order"].get(row.id, [])
        recovery_open = row.id in prefetched["recovery_open_orders"]
    else:
        sandbox_claim = db.get(PaylukOrderCheckout, row.id) if db is not None else None
        attempts = (
            list(
                db.scalars(
                    select(PaymentAttempt)
                    .where(PaymentAttempt.order_id == row.id)
                    .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc())
                )
            )
            if db is not None
            else []
        )
        recovery_open = (
            bool(
                db.scalar(
                    select(PaymentRecovery.attempt_id)
                    .join(PaymentAttempt)
                    .where(
                        PaymentAttempt.order_id == row.id, PaymentRecovery.state == "open"
                    )
                    .limit(1)
                )
            )
            if db is not None
            else False
        )

    tracking = shipments.view(db, row) if db is not None else None
    holds = reservations.order_summary(db, row) if db is not None else []
    canonical = (
        next(
            (attempt for attempt in attempts if attempt.state == "confirmed"),
            attempts[0] if attempts else None,
        )
        if row.status == "paid"
        else (attempts[0] if attempts else None)
    )
    status = effective_status(row)
    case_summary = disputes.summary(db, row) if db is not None else None
    from .order_completion import project as completion
    from api.modules.catalog.models import CatalogProduct
    from api.modules.media.service import trusted_gallery

    snapshot = row.snapshot
    if db is not None and isinstance(snapshot, dict) and isinstance(snapshot.get("items"), list):
        raw_items = snapshot["items"]
        if any(not item.get("product_image_url") for item in raw_items):
            prefetched_photos = prefetched.get("product_photos") if prefetched is not None else None
            enriched_items = []
            for item in raw_items:
                if item.get("product_image_url") or not item.get("product_id"):
                    enriched_items.append(item)
                    continue
                try:
                    product_id = UUID(str(item["product_id"]))
                except (ValueError, TypeError):
                    product_id = None
                if prefetched_photos is not None and product_id in prefetched_photos:
                    photo_url = prefetched_photos[product_id]
                else:
                    product = db.get(CatalogProduct, product_id) if product_id else None
                    photos = trusted_gallery(db, product) if product else []
                    photo_url = photos[0]["url"] if photos else None
                enriched_items.append({**item, "product_image_url": photo_url})
            snapshot = {**snapshot, "items": enriched_items}

    return {
        "id": str(row.id),
        "reference": row.reference,
        "status": status,
        "snapshot": snapshot,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "retention_expires_at": (
            row.expires_at + timedelta(days=settings.COMMERCE_RETENTION_DAYS)
        )
        if not attempts and not row.snapshot.get("store_credit") and not sandbox_claim
        else None,
        "payment_ready": False,
        "payment_total_minor": canonical.quote["payable_total_minor"]
        if canonical
        else None,
        "buyer_taxes_minor": sum(canonical.quote["buyer_taxes"].values())
        if canonical
        else None,
        "recovery_required": recovery_open,
        "completion": completion(db, row, tracking, case_summary)
        if db is not None and not recovery_open
        else None,
        "stock_secured": row.status == "paid"
        or (
            len(holds) == len(row.snapshot["items"])
            and bool(holds)
            and all(h["stock_secured"] for h in holds)
        ),
        "reservations": holds,
        "fulfilment_tracking": tracking,
        "shipping_tracking": _buyer_shipping_tracking(db, row) if db is not None else [],
        "local_dispatch": _buyer_local_dispatch(db, row) if db is not None else None,
        "disputes": case_summary,
        "receipt_confirmation": receipts.summary(db, row, tracking=tracking)
        if db is not None
        else None,
        "fulfilment_authorized": bool(
            tracking and tracking["merchant_actions_available"]
        ),
        "payment_expires_at": (
            attempts[0].expires_at.isoformat()
            if attempts and row.status == "payment_pending"
            else None
        ),
        "payment_status": (
            next(
                (attempt.state for attempt in attempts if attempt.state == "confirmed"),
                attempts[0].state,
            )
            if row.status == "paid"
            else attempts[0].state
        )
        if attempts
        else "unavailable",
        "message": {
            "unpaid": "This order is unpaid. Payment is not available yet.",
            "cancelled": "This unpaid order was cancelled.",
            "expired": "This order has expired.",
            "payment_pending": "The payment result needs confirmation. Do not pay again.",
            "paid": "Payment is confirmed and stock allocated. See the fulfilment timeline for updates."
            if tracking
            else "Payment is confirmed and stock allocated. Fulfilment tracking is not available yet.",
            "refund_required": "Payment needs recovery. No goods were allocated for this payment.",
            "refunded": "The provider confirmed the recovery refund.",
        }[status],
    }


def submit(db, ident, review_id, body):
    checkout.buyer(db, ident)
    cart = locked_cart(db, ident)
    previous = db.scalar(
        select(CheckoutOrder).where(
            CheckoutOrder.buyer_id == ident, CheckoutOrder.client_id == body.client_id
        )
    )
    if previous:
        if previous.review_id != review_id:
            reject("This submission changed. Return to your checkout review.")
        return output(previous, db=db)
    previous = db.scalar(
        select(CheckoutOrder).where(
            CheckoutOrder.buyer_id == ident, CheckoutOrder.review_id == review_id
        )
    )
    if previous:
        return output(previous, db=db)
    review = db.scalar(
        select(CheckoutReview)
        .where(CheckoutReview.id == review_id, CheckoutReview.buyer_id == ident)
        .with_for_update()
    )
    if not review:
        reject("Checkout review unavailable", 404)
    from api.v1.app.store.models.store_model import Store

    store_owner_id = db.scalar(
        select(Store.owner_id).where(Store.id == review.store_id)
    )
    if store_owner_id == ident:
        reject("You cannot purchase from your own store", 422)
    now = utcnow()
    if review.expires_at <= now:
        reject("This review has expired. Prepare a new review from your cart.")
    snapshot, expiry = checkout.validate_selection(
        db, ident, PrepareCheckout.model_validate(review.request), cart, now
    )
    if any(snapshot.get(key) != value for key, value in review.snapshot.items()):
        reject("Checkout terms changed. Prepare a new review from your cart.")
    if snapshot["fulfilment_status"] != "confirmed":
        reject(
            "Choose confirmed delivery or pickup terms before submitting this order."
        )
    terms = db.get(CheckoutFinancialTerms, review.id)
    digest = hashlib.sha256(
        json.dumps(
            review.snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    if not terms or terms.review_digest != digest:
        reject("Financial review needs confirmation. Prepare a new checkout review.")
    # A review is short-lived consent to submit, not the accepted deal's price
    # lifetime. Preserve the original deal deadline after successful submission.
    # Listed/mixed selections retain the review deadline and must be re-reviewed.
    order_expiry = min(expiry, review.expires_at)
    if all(item["agreement_id"] for item in snapshot["items"]):
        from api.modules.offers.models import Agreement

        order_expiry = min(
            db.get(Agreement, UUID(item["agreement_id"])).expires_at
            for item in snapshot["items"]
        )
        promotion = snapshot.get("promotion")
        if promotion and promotion.get("ends_at"):
            order_expiry = min(
                order_expiry, datetime.fromisoformat(promotion["ends_at"])
            )
    # Review estimates stay estimates. No commission lock, provider fee guess,
    # stock hold, fulfilment event or payment session is created here.
    order = CheckoutOrder(
        buyer_id=ident,
        store_id=review.store_id,
        review_id=review.id,
        client_id=body.client_id,
        reference="MP-"
        + now.strftime("%y%m%d")
        + "-"
        + base64.b32encode(secrets.token_bytes(7)).decode().rstrip("="),
        status="unpaid",
        snapshot=copy.deepcopy(review.snapshot),
        financial_terms=copy.deepcopy(terms.terms),
        created_at=now,
        expires_at=order_expiry,
    )
    db.add(order)
    db.flush()
    from . import store_credit
    store_credit.reserve(db, order)
    from .payment_models import OrderAgreement

    for item in snapshot["items"]:
        if item["agreement_id"]:
            aid = UUID(item["agreement_id"])
            if db.get(OrderAgreement, aid):
                reject("This agreement already belongs to an order. Open Your orders.")
            db.add(OrderAgreement(agreement_id=aid, order_id=order.id))
    db.flush()
    selected = {item["key"] for item in snapshot["items"]}
    cart.items = [
        item
        for item in cart.items
        if item["key"] not in selected or item["store_id"] != str(review.store_id)
    ]
    cart.revision += 1
    db.flush()
    return output(order, db=db)


def owned(db, ident, order_id, *, lock=False):
    checkout.buyer(db, ident)
    query = select(CheckoutOrder).where(
        CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == ident
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if not row:
        reject("Order unavailable", 404)
    return row


def read(db, ident, order_id):
    return output(owned(db, ident, order_id), db=db)


def cancel(db, ident, order_id):
    row = owned(db, ident, order_id, lock=True)
    if row.status in {"paid", "refund_required"}:
        reject("Payment needs confirmation before this order can be cancelled.")
    attempt_expired = False
    if row.status == "payment_pending":
        now = utcnow()
        from .payment_models import PaymentAttempt, PaymentRecovery

        attempts = db.scalars(
            select(PaymentAttempt)
            .where(PaymentAttempt.order_id == row.id)
            .with_for_update()
        ).all()
        attempt_expired = bool(attempts) and all(a.expires_at <= now for a in attempts)
        if row.expires_at > now and not attempt_expired:
            reject("Payment needs confirmation before this order can be cancelled.")
        if any(
            a.state in {"confirmed", "refund_required", "refunded", "review"}
            for a in attempts
        ):
            reject("Payment needs confirmation before this order can be cancelled.")
        for attempt in attempts:
            if attempt.state in {"created", "pending", "unknown"}:
                attempt.state = "failed"
                orphan = db.get(PaymentRecovery, (attempt.id, "system:unconfirmed"))
                if orphan and orphan.state == "open":
                    orphan.state = "resolved"
                    orphan.resolved_at = now
        row.status = "unpaid"
        db.flush()
    if row.status == "unpaid":
        from .reservations import release_order

        release_order(db, row.id)
        now = utcnow()
        row.status = "expired" if row.expires_at <= now or attempt_expired else "cancelled"
        from . import store_credit
        use = db.get(store_credit.StoreCreditUse, row.id)
        if use:
            store_credit.lock(db, row.buyer_id)
            store_credit.release_safe(db, use)
        db.flush()
    return output(row, db=db)


def outputs(rows, *, db):
    """Batch-prefetch per-order payment, recovery, and thumbnail data for listings."""
    if not rows:
        return []
    from collections import defaultdict
    from .payment_models import PaymentAttempt, PaymentRecovery
    from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout
    from api.modules.catalog.models import CatalogProduct
    from api.modules.media.service import trusted_gallery

    order_ids = [row.id for row in rows]
    sandbox_claims = {
        c.order_id: c
        for c in db.scalars(
            select(PaylukOrderCheckout).where(PaylukOrderCheckout.order_id.in_(order_ids))
        )
    }
    attempts_by_order: dict = defaultdict(list)
    for attempt in db.scalars(
        select(PaymentAttempt)
        .where(PaymentAttempt.order_id.in_(order_ids))
        .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc())
    ):
        attempts_by_order[attempt.order_id].append(attempt)

    recovery_open_orders = set(
        db.scalars(
            select(PaymentAttempt.order_id)
            .join(PaymentRecovery, PaymentRecovery.attempt_id == PaymentAttempt.id)
            .where(
                PaymentAttempt.order_id.in_(order_ids),
                PaymentRecovery.state == "open",
            )
            .distinct()
        )
    )

    missing_product_ids: set[UUID] = set()
    for row in rows:
        snap = row.snapshot
        if isinstance(snap, dict) and isinstance(snap.get("items"), list):
            for item in snap["items"]:
                if not item.get("product_image_url") and item.get("product_id"):
                    try:
                        missing_product_ids.add(UUID(str(item["product_id"])))
                    except (ValueError, TypeError):
                        continue

    product_photos: dict[UUID, str | None] = {}
    if missing_product_ids:
        for prod in db.scalars(
            select(CatalogProduct).where(CatalogProduct.id.in_(missing_product_ids))
        ):
            photos = trusted_gallery(db, prod)
            product_photos[prod.id] = photos[0]["url"] if photos else None
        for pid in missing_product_ids:
            product_photos.setdefault(pid, None)

    prefetched = {
        "sandbox_claims": sandbox_claims,
        "attempts_by_order": attempts_by_order,
        "recovery_open_orders": recovery_open_orders,
        "product_photos": product_photos,
    }
    return [output(row, db=db, prefetched=prefetched) for row in rows]


def listing(db, ident, *, page=1, state="all", query=""):
    checkout.buyer(db, ident)
    effective = case(
        (
            (CheckoutOrder.status == "unpaid") & (CheckoutOrder.expires_at <= utcnow()),
            "expired",
        ),
        else_=CheckoutOrder.status,
    )
    predicates = [CheckoutOrder.buyer_id == ident]
    if state != "all":
        predicates.append(effective == state)
    if query:
        escaped = (
            "%"
            + query.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            + "%"
        )
        predicates.append(
            or_(
                CheckoutOrder.reference.ilike(escaped),
                CheckoutOrder.snapshot["store_name"].astext.ilike(escaped),
                cast(CheckoutOrder.snapshot["items"], Text).ilike(escaped),
            )
        )
    count = db.scalar(
        select(func.count()).select_from(CheckoutOrder).where(*predicates)
    )
    rows = list(
        db.scalars(
            select(CheckoutOrder)
            .where(*predicates)
            .order_by(CheckoutOrder.created_at.desc(), CheckoutOrder.id.desc())
            .offset((page - 1) * 20)
            .limit(20)
        )
    )
    return {
        "items": outputs(rows, db=db),
        "total": count,
        "page": page,
        "page_size": 20,
    }


def validate(db, ident, order_id, *, now=None):
    """Recheck frozen selections independently of the cart; never authorize money."""
    from types import SimpleNamespace
    from fastapi import HTTPException

    row = owned(db, ident, order_id, lock=True)
    now = now or utcnow()
    state = effective_status(row, now)
    result = {
        "status": "current",
        "checked_at": now,
        "payment_ready": False,
        "stock_secured": False,
        "message": "The saved selections and fulfilment terms still match. Payment remains unavailable.",
    }
    if state != "unpaid":
        return {
            **result,
            "status": state,
            "message": "This unpaid order is no longer active. Review new selections from your cart.",
        }
    review = db.get(CheckoutReview, row.review_id)
    body = PrepareCheckout.model_validate(review.request)
    # Cart removal is already committed. A buyer editing their remaining cart
    # must not change this order or prevent its independent availability check.
    selection = SimpleNamespace(
        revision=body.expected_revision,
        items=[
            {
                **{
                    key: item[key]
                    for key in [
                        "key",
                        "product_id",
                        "variant_id",
                        "unit_id",
                        "quantity",
                        "agreement_id",
                    ]
                },
                "store_id": str(row.store_id),
            }
            for item in row.snapshot["items"]
        ],
    )
    try:
        snapshot, _ = checkout.validate_selection(db, ident, body, selection, now, credit_order_id=row.id)
    except HTTPException as error:
        if error.status_code not in {404, 409, 422}:
            raise
        return {**result, "status": "changed", "message": error.detail}
    if not same_terms(snapshot, row.snapshot):
        return {
            **result,
            "status": "changed",
            "message": "The product or fulfilment terms changed. Review new selections from your cart.",
        }
    return result


def same_terms(snapshot, saved):
    import copy

    def normalized(value):
        data = copy.deepcopy(value)
        for item in data["items"]:
            item.pop("product_version", None)
            item.pop("variant_version", None)
        return data

    return normalized(snapshot) == normalized(saved)


def expire_unpaid(db, *, now=None, limit=100):
    from .reservations import release_order

    now = now or utcnow()
    rows = list(
        db.scalars(
            select(CheckoutOrder)
            .where(CheckoutOrder.status == "unpaid", CheckoutOrder.expires_at <= now)
            .order_by(CheckoutOrder.expires_at, CheckoutOrder.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        release_order(db, row.id, now=now)
        row.status = "expired"
    db.flush()
    return len(rows)
