"""Internal reservation primitives. Public acceptance/payment activation stays gated."""

from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.catalog import service as catalog
from api.modules.catalog.precision import text, decimal_quantity
from api.modules.catalog.observability import observed
from api.modules.conversations.models import NegotiationSession, Conversation
from api.modules.offers.models import Agreement
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import StoreStatus
from api.infrastructure.identity.sessions import eligible
from .reservation_models import StockReservation, StockReservationEvent
from .service import reject


def instant(now):
    now = now or utcnow()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("An aware reservation clock is required")
    return now


def position(db, variant_id, *, skip_locked=False):
    variant = db.get(CatalogVariant, variant_id)
    if not variant:
        reject("Stock selection unavailable", 404)
    product = db.scalar(
        select(CatalogProduct)
        .where(CatalogProduct.id == variant.product_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )
    if not product:
        return None
    variant = db.scalar(
        select(CatalogVariant)
        .where(CatalogVariant.id == variant_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )
    return (product, variant) if variant else None


def result(row, now):
    return {
        "id": str(row.id),
        "state": row.state,
        "expires_at": row.expires_at,
        "quantity_base": text(row.quantity_base),
        "stock_secured": row.state == "active" and row.expires_at > now,
        "payment_ready": False,
    }


def event(db, row, variant, kind, now):
    db.add(
        StockReservationEvent(
            reservation_id=row.id,
            kind=kind,
            reserved_after=variant.reserved_base,
            created_at=now,
        )
    )


@observed("stock.reservation")
def reserve_agreement(db, agreement_id, *, now=None):
    now = instant(now)
    agreement = db.get(Agreement, agreement_id)
    if not agreement:
        reject("Agreement unavailable", 404)
    neg = db.get(NegotiationSession, agreement.negotiation_id)
    conv = db.get(Conversation, neg.conversation_id) if neg else None
    from api.modules.conversations.participants import account_id
    if not conv or account_id(db, conv.buyer_id) != agreement.buyer_id:
        reject("Agreement scope unavailable", 409)
    if agreement.terms.get("stock_policy") != "agreement_reservation":
        reject(
            "Payment-secured selections cannot reserve before confirmed payment", 409
        )
    buyer = db.scalar(
        select(User)
        .where(User.id == agreement.buyer_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    store = db.scalar(
        select(Store)
        .where(Store.id == conv.store_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        not buyer
        or not eligible(buyer)
        or not store
        or store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
        or not store.accepting_orders
    ):
        reject("Agreement participants are unavailable", 409)
    locked = position(db, neg.variant_id)
    if not locked:
        reject("Stock selection unavailable", 409)
    product, variant = locked
    if product.id != neg.product_id or product.store_id != store.id:
        reject("Agreement selection changed", 409)
    previous = db.scalar(
        select(StockReservation)
        .where(StockReservation.agreement_id == agreement.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if previous:
        return result(previous, now)
    if agreement.created_at > now or agreement.expires_at <= now:
        reject("Agreement expired or not yet valid", 409)
    minutes = agreement.terms.get("reservation_minutes")
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        reject("Reservation terms unavailable", 409)
    quote = catalog.quote(db, neg.product_id, neg.variant_id, neg.unit_id, neg.quantity)
    if (" · ".join(variant.attributes.values()) or "Standard") != agreement.terms.get(
        "variant_name"
    ):
        reject("Agreement variant changed", 409)
    quantity = decimal_quantity(agreement.terms["base_quantity"])
    if quantity <= 0 or quantity != Decimal(quote["base_quantity"]):
        reject("Agreement conversion changed", 409)
    row = StockReservation(
        agreement_id=agreement.id,
        variant_id=variant.id,
        quantity_base=quantity,
        state="active",
        created_at=now,
        expires_at=min(agreement.expires_at, now + timedelta(minutes=minutes)),
    )
    db.add(row)
    db.flush()
    variant.reserved_base += quantity
    variant.version += 1
    product.version += 1
    event(db, row, variant, "created", now)
    db.flush()
    return result(row, now)


@observed("stock.reservation")
def release(db, reservation_id, *, now=None, expired_only=False, skip_locked=False):
    now = instant(now)
    first = db.get(StockReservation, reservation_id)
    if not first:
        return None
    locked = position(db, first.variant_id, skip_locked=skip_locked)
    if not locked:
        return None
    product, variant = locked
    row = db.scalar(
        select(StockReservation)
        .where(StockReservation.id == reservation_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )
    if not row:
        return None
    if row.state != "active" or (expired_only and row.expires_at > now):
        return {**result(row, now), "changed": False}
    # Never clamp a broken counter; fail the transaction for reconciliation.
    if variant.reserved_base < row.quantity_base:
        raise RuntimeError("Reservation stock balance requires reconciliation")
    variant.reserved_base -= row.quantity_base
    variant.version += 1
    product.version += 1
    row.state = "expired" if row.expires_at <= now else "released"
    event(db, row, variant, row.state, now)
    db.flush()
    return {**result(row, now), "changed": True}


def expire_for_variant(db, variant_id, *, now=None, limit=50):
    """Lazily release expired reservations for a single variant at checkout."""
    now = instant(now)
    ids = list(
        db.scalars(
            select(StockReservation.id)
            .where(
                StockReservation.variant_id == variant_id,
                StockReservation.state == "active",
                StockReservation.expires_at <= now,
            )
            .order_by(StockReservation.expires_at, StockReservation.id)
            .limit(limit)
        )
    )
    expired = 0
    for ident in ids:
        value = release(db, ident, now=now, expired_only=True, skip_locked=True)
        if value and value["state"] == "expired" and value.get("changed"):
            expired += 1
    return expired


def expire_due(db, *, now=None, limit=100):
    now = instant(now)
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Use a bounded expiry batch")
    # Select candidates without locking holds ahead of product/variant locks.
    # Every mutation follows product -> variant -> reservation, including sweeps.
    ids = list(
        db.scalars(
            select(StockReservation.id)
            .where(
                StockReservation.state == "active", StockReservation.expires_at <= now
            )
            .order_by(StockReservation.expires_at, StockReservation.id)
            .limit(limit)
        )
    )
    completed = 0
    for ident in ids:
        value = release(db, ident, now=now, expired_only=True, skip_locked=True)
        if value and value["state"] == "expired" and value.get("changed"):
            completed += 1
    return {"examined": len(ids), "expired": completed}


def credit(db, agreement_id, owner_id, variant_id, *, now=None):
    """Internal owned capacity allowance; never accepted from an HTTP payload."""
    if not agreement_id:
        return Decimal(0)
    row = db.scalar(
        select(StockReservation)
        .join(Agreement)
        .where(
            StockReservation.agreement_id == agreement_id,
            Agreement.buyer_id == owner_id,
            StockReservation.variant_id == variant_id,
            StockReservation.state == "active",
            StockReservation.expires_at > instant(now),
        )
    )
    return row.quantity_base if row else Decimal(0)


def release_order(db, order_id, *, now=None):
    from .payment_models import OrderAgreement

    rows = list(
        db.execute(
            select(
                StockReservation.id,
                CatalogVariant.product_id,
                StockReservation.variant_id,
            )
            .join(
                OrderAgreement,
                OrderAgreement.agreement_id == StockReservation.agreement_id,
            )
            .join(CatalogVariant, CatalogVariant.id == StockReservation.variant_id)
            .where(OrderAgreement.order_id == order_id)
            .order_by(
                CatalogVariant.product_id,
                StockReservation.variant_id,
                StockReservation.id,
            )
        )
    )
    for ident, _, _ in rows:
        release(db, ident, now=now)


def order_summary(db, order, *, now=None):
    from .payment_models import OrderAgreement

    rows = list(
        db.scalars(
            select(StockReservation)
            .join(
                OrderAgreement,
                OrderAgreement.agreement_id == StockReservation.agreement_id,
            )
            .where(OrderAgreement.order_id == order.id)
        )
    )
    by_agreement = {str(row.agreement_id): row for row in rows}
    now = instant(now)
    items = []
    for line in order.snapshot["items"]:
        hold = by_agreement.get(line.get("agreement_id"))
        if hold:
            items.append(
                {
                    "product_name": line["product_name"],
                    "quantity": line["quantity"],
                    "unit_name": line["unit_name"],
                    "state": hold.state,
                    "expires_at": min(hold.expires_at, order.expires_at),
                    "stock_secured": (
                        hold.state == "active"
                        and min(hold.expires_at, order.expires_at) > now
                        and order.status in {"unpaid", "payment_pending"}
                    ),
                }
            )
    return items
