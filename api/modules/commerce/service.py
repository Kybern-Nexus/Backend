"""Cart contents are purchase intent, never stock holds or payment authority."""

from decimal import Decimal
from uuid import UUID, uuid5, NAMESPACE_URL
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from fastapi import HTTPException

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.catalog.precision import text, converted, decimal_quantity
from api.modules.conversations.models import NegotiationSession
from api.modules.offers.models import Agreement
from api.v1.app.store.models.store_model import Store
from .models import Cart

MAX_ITEMS = 100
SELF_PURCHASE_DETAIL = "You cannot purchase from your own store"


def reject(message, code=409):
    raise HTTPException(code, message)


def _store_owner_for_product(db, product_id):
    return db.scalar(
        select(Store.owner_id)
        .join(CatalogProduct, CatalogProduct.store_id == Store.id)
        .where(CatalogProduct.id == product_id)
    )


def locked_cart(db, owner_id):
    db.execute(
        insert(Cart)
        .values(owner_id=owner_id, revision=0, items=[])
        .on_conflict_do_nothing()
    )
    return db.scalar(
        select(Cart)
        .where(Cart.owner_id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def selection_key(product, variant, unit, agreement):
    return str(
        uuid5(
            NAMESPACE_URL,
            f"martsplaza:cart:{product}:{variant}:{unit}:{agreement or 'listed'}",
        )
    )


def agreement_for(db, owner_id, agreement_id, product, variant, unit, quantity):
    row = db.get(Agreement, agreement_id)
    if not row or row.buyer_id != owner_id:
        reject("Agreement unavailable", 404)
    neg = db.get(NegotiationSession, row.negotiation_id)
    if not neg or (neg.product_id, neg.variant_id, neg.unit_id, neg.quantity) != (
        product,
        variant,
        unit,
        quantity,
    ):
        reject("An agreed price applies only to its original product and quantity")
    selected_unit = db.get(CatalogUnit, unit)
    selected_variant = db.get(CatalogVariant, variant)
    if (
        not selected_unit
        or not selected_variant
        or text(converted(quantity, selected_unit.base_units_per_unit))
        != row.terms["base_quantity"]
        or (" · ".join(selected_variant.attributes.values()) or "Standard")
        != row.terms["variant_name"]
    ):
        reject(
            "The agreed selection changed. Review it with the seller before checkout."
        )
    if row.expires_at <= utcnow():
        reject("This agreement has expired. Negotiate a new offer.")
    return row


def put_item(db, owner_id, body):
    from . import reservations

    store_owner_id = _store_owner_for_product(db, body.product_id)
    if store_owner_id is not None and store_owner_id == owner_id:
        reject(SELF_PURCHASE_DETAIL, 422)
    row = locked_cart(db, owner_id)
    key = selection_key(
        body.product_id, body.variant_id, body.unit_id, body.agreement_id
    )
    current = next((item for item in row.items if item["key"] == key), None)
    # Repeating the same absolute selection does not increment quantity/revision.
    # It remains a cart intent; availability is always rechecked on reads/checkout.
    if current and current["quantity"] == text(body.quantity):
        return view(db, owner_id)
    if body.expected_revision != row.revision:
        reject("Your cart changed. Refresh it before updating this selection.")
    if not current and len(row.items) >= MAX_ITEMS:
        reject("Your cart is full. Remove a selection before adding another.")
    product = catalog.public_product(db, body.product_id)
    catalog.quote(
        db,
        body.product_id,
        body.variant_id,
        body.unit_id,
        body.quantity,
        reserved_credit=reservations.credit(
            db, body.agreement_id, owner_id, body.variant_id
        ),
    )
    variant = db.get(CatalogVariant, body.variant_id)
    unit = db.get(CatalogUnit, body.unit_id)
    store = db.get(Store, product.store_id)
    if store and store.owner_id == owner_id:
        reject(SELF_PURCHASE_DETAIL, 422)
    agreement = (
        agreement_for(
            db,
            owner_id,
            body.agreement_id,
            body.product_id,
            body.variant_id,
            body.unit_id,
            body.quantity,
        )
        if body.agreement_id
        else None
    )
    item = {
        "key": key,
        "product_id": str(product.id),
        "variant_id": str(variant.id),
        "unit_id": str(unit.id),
        "store_id": str(store.id),
        "agreement_id": str(agreement.id) if agreement else None,
        "quantity": text(body.quantity),
        "product_name": product.name,
        "variant_name": " · ".join(variant.attributes.values()) or "Standard",
        "unit_name": unit.name,
        "store_name": store.store_name,
        "accepted_total_minor": agreement.total_minor if agreement else None,
    }
    row.items = (
        [item if old["key"] == key else old for old in row.items]
        if current
        else [*row.items, item]
    )
    row.revision += 1
    db.flush()
    return view(db, owner_id)


def view(db, owner_id, *, selection=None):
    from . import reservations

    row = selection if selection is not None else db.get(Cart, owner_id)
    groups = {}
    for saved in row.items if row else []:
        item = dict(saved)
        item["total_minor"] = None
        item["availability"] = "unavailable"
        try:
            with db.begin_nested():
                quote = catalog.quote(
                    db,
                    UUID(saved["product_id"]),
                    UUID(saved["variant_id"]),
                    UUID(saved["unit_id"]),
                    Decimal(saved["quantity"]),
                    reserved_credit=reservations.credit(
                        db,
                        UUID(saved["agreement_id"]) if saved["agreement_id"] else None,
                        owner_id,
                        UUID(saved["variant_id"]),
                    ),
                )
                product = db.get(CatalogProduct, UUID(saved["product_id"]))
                variant = db.get(CatalogVariant, UUID(saved["variant_id"]))
                unit = db.get(CatalogUnit, UUID(saved["unit_id"]))
                store = db.get(Store, product.store_id)
                from api.modules.media.service import trusted_gallery, trusted_logo

                photos = trusted_gallery(db, product) if product else []
                photo_url = photos[0]["url"] if photos else None
                item.update(
                    product_name=product.name,
                    product_image_url=photo_url,
                    variant_name=" · ".join(variant.attributes.values()) or "Standard",
                    unit_name=unit.name,
                    store_name=store.store_name,
                    store_logo_url=trusted_logo(db, store),
                )
                if saved["agreement_id"]:
                    agreement = agreement_for(
                        db,
                        owner_id,
                        UUID(saved["agreement_id"]),
                        UUID(saved["product_id"]),
                        UUID(saved["variant_id"]),
                        UUID(saved["unit_id"]),
                        Decimal(saved["quantity"]),
                    )
                    item["total_minor"] = agreement.total_minor
                    item["terms"] = agreement.terms
                    for name in ("product_name", "variant_name", "unit_name"):
                        item[name] = agreement.terms[name]
                    item["expires_at"] = agreement.expires_at
                else:
                    item["total_minor"] = quote["total_minor"]
                if store and store.owner_id == owner_id:
                    item["availability"] = "unavailable"
                    item["notice"] = "You cannot purchase from your own store."
                else:
                    item["availability"] = "available"
        except HTTPException:
            owned_store = db.get(Store, UUID(saved["store_id"]))
            if owned_store and owned_store.owner_id == owner_id:
                item["notice"] = "You cannot purchase from your own store."
            else:
                item["notice"] = (
                    "This selection needs review before checkout. Availability or terms may have changed."
                )
        group = groups.setdefault(
            saved["store_id"],
            {
                "store_id": saved["store_id"],
                "store_name": item["store_name"],
                "store_logo_url": item.get("store_logo_url"),
                "items": [],
            },
        )
        group["items"].append(item)
    from .promotions import preview

    for group in groups.values():
        store = db.get(Store, UUID(group["store_id"]))
        if store and not group.get("store_logo_url"):
            from api.modules.media.service import trusted_logo

            group["store_logo_url"] = trusted_logo(db, store)
        group["promotion"] = preview(db, store, group["items"]) if store else None
    return {
        "revision": row.revision if row else 0,
        "stores": list(groups.values()),
        "stock_secured": False,
        "creates_order": False,
    }


def remove_item(db, owner_id, key, expected_revision):
    row = locked_cart(db, owner_id)
    if not any(item["key"] == str(key) for item in row.items):
        return view(db, owner_id)
    if row.revision != expected_revision:
        reject("Your cart changed. Refresh it before removing this selection.")
    row.items = [item for item in row.items if item["key"] != str(key)]
    row.revision += 1
    db.flush()
    return view(db, owner_id)


def merge_guest(db, guest_id, user_id):
    """Carry listed quantities exactly; preserve each immutable agreement once."""
    source = db.get(Cart, guest_id)
    if not source:
        return
    rows = {
        owner: locked_cart(db, owner) for owner in sorted((guest_id, user_id), key=str)
    }
    source, target = rows[guest_id], rows[user_id]
    owned_store_ids = {
        str(sid)
        for sid in db.scalars(select(Store.id).where(Store.owner_id == user_id))
    }
    items = {item["key"]: item for item in target.items}
    # Listed quantities combine exactly; one agreement can never be multiplied.
    for item in source.items:
        if item.get("store_id") in owned_store_ids:
            continue
        existing = items.get(item["key"])
        if existing and not item["agreement_id"]:
            try:
                quantity = decimal_quantity(
                    text(Decimal(existing["quantity"]) + Decimal(item["quantity"]))
                )
            except ValueError:
                reject("Resolve cart quantities before linking this guest session.")
            items[item["key"]] = {**existing, "quantity": text(quantity)}
        else:
            items.setdefault(item["key"], item)
    if len(items) > MAX_ITEMS:
        reject("Resolve the full guest cart before linking it to this account.")
    target.items = list(items.values())
    target.revision += 1
    db.delete(source)


def add_agreement(db, owner_id, agreement_id, expected_revision):
    """Derive the original selection server-side; buyers cannot alter its terms."""
    agreement = db.get(Agreement, agreement_id)
    if not agreement or agreement.buyer_id != owner_id:
        reject("Agreement unavailable", 404)
    neg = db.get(NegotiationSession, agreement.negotiation_id)
    if not neg:
        reject("Agreement unavailable", 404)
    store_owner_id = _store_owner_for_product(db, neg.product_id)
    if store_owner_id is not None and store_owner_id == owner_id:
        reject(SELF_PURCHASE_DETAIL, 422)
    from .schemas import PutItem

    return put_item(
        db,
        owner_id,
        PutItem(
            expected_revision=expected_revision,
            product_id=neg.product_id,
            variant_id=neg.variant_id,
            unit_id=neg.unit_id,
            quantity=neg.quantity,
            agreement_id=agreement.id,
        ),
    )
