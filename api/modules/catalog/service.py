"""Caller-owned transactions; stock, history and catalog versions change together."""

from decimal import Decimal
from fractions import Fraction
from math import ceil
from uuid import uuid4
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .models import (
    CatalogProduct as Product,
    CatalogVariant as Variant,
    CatalogUnit as Unit,
    StockMovement,
)
from .precision import MAX_QUANTITY, converted, aligned, text, line_amount
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType, StoreStatus


def reject(message, status=422):
    raise HTTPException(status, message, headers={"Cache-Control": "no-store, private"})


def owned_store(db, user, store_id=None):
    if user.role != RoleType.MERCHANT:
        reject("Merchant access required", 403)
    query = select(Store).where(Store.owner_id == user.id, Store.deleted_at.is_(None))
    if store_id:
        query = query.where(Store.id == store_id)
    store = db.execute(query.with_for_update(read=True)).scalar_one_or_none()
    if not store:
        reject("Store not found", 404)
    if store.store_status == StoreStatus.SUSPENDED:
        reject("Suspended stores require platform review", 403)
    return store


def owned_product(db, user, ident):
    store = owned_store(db, user)
    product = db.execute(
        select(Product)
        .where(Product.id == ident, Product.store_id == store.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if product is None:
        reject("Product not found", 404)
    return product


def owned_variant(db, user, ident):
    store = owned_store(db, user)
    variant = db.execute(
        select(Variant)
        .join(Product, Product.id == Variant.product_id)
        .where(Variant.id == ident, Product.store_id == store.id)
    ).scalar_one_or_none()
    if not variant:
        reject("Variant not found", 404)
    product = owned_product(db, user, variant.product_id)
    variant = db.execute(
        select(Variant)
        .where(Variant.id == ident)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    return product, variant


def require_version(row, expected):
    if expected is not None and row.version != expected:
        reject("This record changed. Reload before saving.", 409)


def effective(product, variant):
    return (
        variant.asking_price_minor
        if variant.asking_price_minor is not None
        else product.asking_price_minor,
        variant.private_minimum_minor
        if variant.private_minimum_minor is not None
        else product.private_minimum_minor,
    )


def validate_unit(product, unit):
    try:
        if not aligned(unit.minimum_quantity, unit.increment):
            reject("Minimum quantity must be a multiple of the increment")
        for quantity in (unit.minimum_quantity, unit.increment):
            base = converted(quantity, unit.base_units_per_unit)
            if product.quantity_kind == "count" and not aligned(base, Decimal(1)):
                reject("Counted items require whole base items")
        if unit.name != product.base_unit and not unit.description.strip():
            reject("Explain the size of a custom measure")
        if unit.name == product.base_unit and unit.base_units_per_unit != 1:
            reject("The base unit must convert to exactly one base unit")
    except ValueError as exc:
        reject(str(exc))


def validate_publication(db, product):
    variants = (
        db.execute(
            select(Variant).where(
                Variant.product_id == product.id, Variant.active.is_(True)
            )
        )
        .scalars()
        .all()
    )
    if not variants:
        reject("Add at least one active variant before publishing")
    for variant in variants:
        asking, minimum = effective(product, variant)
        if product.negotiable and (minimum is None or not 0 < minimum <= asking):
            # This response is only available on the authenticated merchant write path.
            reject(
                "Every negotiable variant needs a positive minimum no higher than its asking price"
            )
        units = (
            db.execute(
                select(Unit).where(Unit.variant_id == variant.id, Unit.active.is_(True))
            )
            .scalars()
            .all()
        )
        if not units:
            reject("Every active variant requires a selling unit")
        for unit in units:
            validate_unit(product, unit)
            try:
                base = converted(unit.minimum_quantity, unit.base_units_per_unit)
                amount = line_amount(asking, base, product.price_basis_quantity)
                if (
                    product.negotiable
                    and line_amount(
                        minimum, base, product.price_basis_quantity, minimum=True
                    )
                    > amount
                ):
                    reject(
                        "Increase the minimum quantity to support exact money rounding"
                    )
            except ValueError as exc:
                reject(str(exc))


def create_product(db, user, body):
    store = owned_store(db, user)
    values = body.model_dump(exclude={"image_url"})
    if values["quantity_kind"] == "count" and not aligned(
        values["price_basis_quantity"], Decimal(1)
    ):
        reject("Counted items require a whole-item price basis")
    product = Product(
        id=uuid4(),
        store_id=store.id,
        image_url=str(body.image_url) if body.image_url else None,
        **values,
    )
    db.add(product)
    db.flush()
    return product


def update_product(db, user, ident, body):
    product = owned_product(db, user, ident)
    require_version(product, body.expected_version)
    for key, value in body.model_dump(
        exclude_unset=True, exclude={"expected_version"}
    ).items():
        if value is None and key not in {
            "private_minimum_minor",
            "image_url",
            "default_variant_id",
        }:
            reject("Required product fields cannot be cleared")
        if key == "default_variant_id" and value is not None:
            variant = db.scalar(
                select(Variant).where(
                    Variant.id == value, Variant.product_id == product.id
                )
            )
            if not variant:
                reject("Selected featured variant does not belong to this product", 404)
            if not variant.active:
                reject("Featured variant must be active")
        setattr(product, key, str(value) if key == "image_url" and value else value)
    db.flush()
    if product.state == "published":
        validate_publication(db, product)
        from api.modules.commerce.benefits import record_first_activation

        record_first_activation(db, db.get(Store, product.store_id))
    product.version += 1
    return product


def add_variant(db, user, product_id, body):
    product = owned_product(db, user, product_id)
    require_version(product, body.expected_product_version)
    values = body.model_dump(exclude={"units", "sku", "expected_product_version"})
    custom = body.sku.strip() if body.sku else None
    for _ in range(3):
        sku = custom or generated_sku()
        if code_in_use(db, product.id, sku):
            if custom:
                reject(CODE_IN_USE, 409)
            continue
        try:
            with db.begin_nested():
                variant = Variant(id=uuid4(), product_id=product.id, sku=sku, **values)
                db.add(variant)
                db.flush()
            break
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                != "uq_catalog_variant_sku"
            ):
                raise
            if custom:
                reject(CODE_IN_USE, 409)
    else:
        reject("We couldn't create a product code. Please try again.", 503)
    for unit in body.units:
        add_unit_to_variant(db, product, variant, unit)
    if product.state == "published":
        validate_publication(db, product)
    product.version += 1
    return variant


CODE_IN_USE = "This product code is already in use. Please enter a different one."


def generated_sku():
    return "MP-" + uuid4().hex.upper()


def code_in_use(db, product_id, sku, excluding=None):
    return (
        db.scalar(
            select(Variant.id).where(
                Variant.product_id == product_id,
                Variant.sku == sku,
                True if excluding is None else Variant.id != excluding,
            )
        )
        is not None
    )


def add_unit_to_variant(db, product, variant, body):
    if db.execute(
        select(Unit.id).where(Unit.variant_id == variant.id, Unit.name == body.name)
    ).first():
        reject("Selling unit already exists", 409)
    unit = Unit(id=uuid4(), variant_id=variant.id, **body.model_dump())
    validate_unit(product, unit)
    db.add(unit)
    db.flush()
    return unit


def add_unit(db, user, ident, body):
    product, variant = owned_variant(db, user, ident)
    unit = add_unit_to_variant(db, product, variant, body)
    if product.state == "published":
        validate_publication(db, product)
    product.version += 1
    variant.version += 1
    return unit


def update_variant(db, user, ident, body):
    product, variant = owned_variant(db, user, ident)
    require_version(product, body.expected_product_version)
    require_version(variant, body.expected_version)
    values = body.model_dump(
        exclude_unset=True, exclude={"expected_version", "expected_product_version"}
    )
    if not values.get("sku"):
        values.pop(
            "sku", None
        )  # Blank/omitted customization never regenerates an existing code.
    if "sku" in values and code_in_use(db, product.id, values["sku"], variant.id):
        reject(CODE_IN_USE, 409)
    try:
        with db.begin_nested():
            for key, value in values.items():
                if value is None and key not in {
                    "asking_price_minor",
                    "private_minimum_minor",
                }:
                    reject("Please keep a name and settings for this product option.")
                setattr(variant, key, value)
            db.flush()
    except IntegrityError as exc:
        if (
            getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == "uq_catalog_variant_sku"
        ):
            reject(CODE_IN_USE, 409)
        raise
    if product.state == "published":
        validate_publication(db, product)
    variant.version += 1
    product.version += 1
    return variant


def unit_dict(unit):
    return {
        "id": str(unit.id),
        "name": unit.name,
        "description": unit.description,
        "base_units_per_unit": text(unit.base_units_per_unit),
        "minimum_quantity": text(unit.minimum_quantity),
        "increment": text(unit.increment),
        "active": unit.active,
    }


def public_unit_dict(product, variant, unit):
    # The configured minimum is a lower bound; valid quantities must also align
    # to the increment. Fractions avoid rounded division near decimal bounds.
    steps = ceil(Fraction(unit.minimum_quantity) / Fraction(unit.increment))
    first_quantity = steps * unit.increment
    available = bool(variant.active and unit.active)
    try:
        base = converted(first_quantity, unit.base_units_per_unit)
        available = (
            available
            and first_quantity <= MAX_QUANTITY
            and (base <= variant.on_hand_base - variant.reserved_base)
        )
        if product.quantity_kind == "count":
            available = available and aligned(base, Decimal(1))
    except ValueError:
        available = False
    return {
        **unit_dict(unit),
        "minimum_order_quantity": text(first_quantity),
        "available": bool(available),
    }


def variant_dict(
    db,
    product,
    variant,
    *,
    private=False,
    variant_photos=None,
    default_variant_id=None,
    preloaded_units=None,
):
    asking, minimum = effective(product, variant)
    unit_rows = (
        preloaded_units
        if preloaded_units is not None
        else db.execute(
            select(Unit)
            .where(Unit.variant_id == variant.id)
            .where(True if private else Unit.active.is_(True))
            .order_by(Unit.name)
        ).scalars()
    )
    units = [
        unit_dict(u) if private else public_unit_dict(product, variant, u)
        for u in unit_rows
    ]
    photos = list(variant_photos) if variant_photos is not None else []
    data = {
        "id": str(variant.id),
        "sku": variant.sku,
        "attributes": variant.attributes,
        "asking_price_minor": asking,
        "image_url": photos[0]["url"] if photos else None,
        "images": photos,
        "is_default": bool(default_variant_id and variant.id == default_variant_id),
        "available": bool(
            variant.active and variant.on_hand_base > variant.reserved_base
        )
        if private
        else any(unit["available"] for unit in units),
        "active": variant.active,
        "version": variant.version,
        "units": units,
    }
    if private:
        data.update(
            private_minimum_minor=variant.private_minimum_minor,
            effective_private_minimum_minor=minimum,
            asking_price_override_minor=variant.asking_price_minor,
            on_hand_base=text(variant.on_hand_base),
            reserved_base=text(variant.reserved_base),
        )
    return data


def _assemble_product_dict(
    db,
    product,
    *,
    store,
    logo_url,
    photos,
    variant_rows,
    units_by_variant=None,
    private=False,
):
    photos_by_variant = {}
    for photo in photos:
        vid = photo.get("variant_id")
        if vid:
            photos_by_variant.setdefault(vid, []).append(photo)

    default_vid = getattr(product, "default_variant_id", None)
    if default_vid and not any(v.id == default_vid for v in variant_rows):
        default_vid = None
    if default_vid is None and variant_rows:
        default_vid = variant_rows[0].id
    if default_vid:
        variant_rows = sorted(variant_rows, key=lambda v: v.id != default_vid)

    serialized_variants = [
        variant_dict(
            db,
            product,
            v,
            private=private,
            variant_photos=photos_by_variant.get(str(v.id), []),
            default_variant_id=default_vid,
            preloaded_units=(
                units_by_variant.get(v.id, [])
                if units_by_variant is not None
                else None
            ),
        )
        for v in variant_rows
    ]

    featured_variant = serialized_variants[0] if serialized_variants else None
    cover_url = (
        featured_variant["image_url"]
        if featured_variant and featured_variant.get("image_url")
        else (photos[0]["url"] if photos else None)
    )
    active_prices = [
        v["asking_price_minor"] for v in serialized_variants if v.get("active", True)
    ]
    price_range_minor = (
        [min(active_prices), max(active_prices)]
        if active_prices and min(active_prices) != max(active_prices)
        else None
    )

    result = {
        "id": str(product.id),
        "store": {
            "id": str(store.id),
            "name": store.store_name,
            "slug": store.slug,
            "location": store.location,
            "logo_url": logo_url,
            "verification_state": getattr(store, "verification_state", "unverified"),
            "is_verified": getattr(store, "verification_state", "unverified")
            == "verified",
            "accepting_orders": store.accepting_orders
            and store.store_status == StoreStatus.ACTIVE,
        },
        "name": product.name,
        "description": product.description,
        "category": product.category,
        "attributes": product.attributes,
        "image_url": cover_url,
        "images": photos,
        "default_variant_id": str(default_vid) if default_vid else None,
        "price_range_minor": price_range_minor,
        "currency": product.currency,
        "quantity_kind": product.quantity_kind,
        "base_unit": product.base_unit,
        "price_basis_quantity": text(product.price_basis_quantity),
        "asking_price_minor": product.asking_price_minor,
        "negotiable": product.negotiable,
        "state": product.state,
        "version": product.version,
        "variants": serialized_variants,
    }
    if private:
        result["private_minimum_minor"] = product.private_minimum_minor
    return result


def product_dict(db, product, *, private=False):
    from api.modules.media.service import trusted_gallery, trusted_logo

    store = db.get(Store, product.store_id)
    photos = trusted_gallery(db, product)
    query = (
        select(Variant).where(Variant.product_id == product.id).order_by(Variant.sku)
    )
    if not private:
        query = query.where(Variant.active.is_(True))
    variant_rows = list(db.execute(query).scalars())
    return _assemble_product_dict(
        db,
        product,
        store=store,
        logo_url=trusted_logo(db, store),
        photos=photos,
        variant_rows=variant_rows,
        private=private,
    )


def product_dicts(db, products, *, private=False):
    """Batch-hydrate a list of products in ~5 queries instead of O(N*7)."""
    items = list(products)
    if not items:
        return []
    if len(items) == 1:
        return [product_dict(db, items[0], private=private)]

    from api.modules.media.models import MediaAsset, ProductPhoto
    from api.modules.media.service import (
        logo_asset_id,
        trusted_gallery,
        url as media_url,
    )

    product_ids = [p.id for p in items]
    store_ids = {p.store_id for p in items}

    stores = {
        s.id: s for s in db.scalars(select(Store).where(Store.id.in_(store_ids)))
    }

    logo_ids = {}
    for sid, st in stores.items():
        if st and st.logo_url:
            aid = logo_asset_id(st.logo_url)
            if aid:
                logo_ids[sid] = aid
    logo_assets = (
        {
            a.id: a
            for a in db.scalars(
                select(MediaAsset).where(
                    MediaAsset.id.in_(set(logo_ids.values())),
                    MediaAsset.product_id.is_(None),
                    MediaAsset.state == "public",
                )
            )
        }
        if logo_ids
        else {}
    )
    logos_by_store = {}
    for sid, aid in logo_ids.items():
        asset = logo_assets.get(aid)
        if asset and asset.store_id == sid:
            logos_by_store[sid] = media_url(asset.id)

    v_query = (
        select(Variant)
        .where(Variant.product_id.in_(product_ids))
        .order_by(Variant.sku)
    )
    if not private:
        v_query = v_query.where(Variant.active.is_(True))
    all_variants = list(db.scalars(v_query))
    variants_by_product: dict = {}
    for v in all_variants:
        variants_by_product.setdefault(v.product_id, []).append(v)

    units_by_variant: dict = {}
    if all_variants:
        u_query = (
            select(Unit)
            .where(Unit.variant_id.in_([v.id for v in all_variants]))
            .order_by(Unit.name)
        )
        if not private:
            u_query = u_query.where(Unit.active.is_(True))
        for u in db.scalars(u_query):
            units_by_variant.setdefault(u.variant_id, []).append(u)

    photo_rows = db.execute(
        select(ProductPhoto.product_id, MediaAsset, ProductPhoto.variant_id)
        .join(MediaAsset, MediaAsset.id == ProductPhoto.asset_id)
        .where(
            ProductPhoto.product_id.in_(product_ids),
            MediaAsset.product_id == ProductPhoto.product_id,
            MediaAsset.state == "public",
        )
        .order_by(ProductPhoto.position, ProductPhoto.asset_id)
    ).all()
    galleries_by_product: dict = {}
    for pid, asset, vid in photo_rows:
        galleries_by_product.setdefault(pid, []).append(
            {
                "id": str(asset.id),
                "url": media_url(asset.id),
                "variant_id": str(vid) if vid else None,
            }
        )

    results = []
    for p in items:
        store = stores.get(p.store_id)
        if not store:
            continue
        photos = galleries_by_product.get(p.id)
        if photos is None:
            photos = trusted_gallery(db, p) if p.image_url else []
        results.append(
            _assemble_product_dict(
                db,
                p,
                store=store,
                logo_url=logos_by_store.get(p.store_id),
                photos=photos,
                variant_rows=variants_by_product.get(p.id, []),
                units_by_variant=units_by_variant,
                private=private,
            )
        )
    return results


def public_product(db, ident):
    product = db.execute(
        select(Product)
        .join(Store, Store.id == Product.store_id)
        .where(
            Product.id == ident,
            Product.state == "published",
            Store.deleted_at.is_(None),
            Store.store_status == StoreStatus.ACTIVE,
        )
    ).scalar_one_or_none()
    if not product:
        reject("Product not found", 404)
    return product


def public_list(db, *, store_id=None, page=1, size=20):
    query = (
        select(Product)
        .join(Store, Store.id == Product.store_id)
        .where(
            Product.state == "published",
            Store.deleted_at.is_(None),
            Store.store_status == StoreStatus.ACTIVE,
        )
    )
    if store_id:
        query = query.where(Product.store_id == store_id)
    rows = list(
        db.execute(
            query.order_by(Product.created_at.desc(), Product.id)
            .offset((page - 1) * size)
            .limit(size)
        ).scalars()
    )
    return product_dicts(db, rows)


def quote(db, product_id, variant_id, unit_id, quantity, *, reserved_credit=Decimal(0)):
    product = public_product(db, product_id)
    variant = db.get(Variant, variant_id)
    unit = db.get(Unit, unit_id)
    if (
        not variant
        or variant.product_id != product.id
        or not unit
        or unit.variant_id != variant.id
    ):
        reject("Variant or unit not found", 404)
    if (
        not variant.active
        or not unit.active
        or not db.get(Store, product.store_id).accepting_orders
    ):
        reject("This selection is unavailable", 409)
    if quantity < unit.minimum_quantity or not aligned(quantity, unit.increment):
        reject("Quantity does not match the minimum and allowed increment")
    try:
        base = converted(quantity, unit.base_units_per_unit)
        if reserved_credit < 0 or reserved_credit > variant.reserved_base:
            reject("Reserved capacity changed", 409)
        if base > variant.on_hand_base - variant.reserved_base + reserved_credit:
            reject("The requested quantity is unavailable", 409)
        asking, minimum = effective(product, variant)
        total = line_amount(asking, base, product.price_basis_quantity)
        if product.negotiable:
            # Fractional kobo must never place a listed quote below its authority.
            floor = line_amount(
                minimum, base, product.price_basis_quantity, minimum=True
            )
            total = max(total, floor)
    except ValueError as exc:
        reject(str(exc))
    return {
        "product_id": str(product.id),
        "variant_id": str(variant.id),
        "unit_id": str(unit.id),
        "quantity": text(quantity),
        "base_quantity": text(base),
        "currency": product.currency,
        "total_minor": total,
        "product_version": product.version,
        "variant_version": variant.version,
        "stock_secured": False,
    }


def movement_dict(row):
    return {
        "id": str(row.id),
        "variant_id": str(row.variant_id),
        "command_id": str(row.command_id),
        "kind": row.kind,
        "quantity": text(row.quantity),
        "delta_base": text(row.delta_base),
        "balance_after": text(row.balance_after),
        "reason": row.reason,
        "external_total_minor": row.external_total_minor,
        "created_at": row.created_at,
        "provenance": "merchant_recorded_external_sale"
        if row.kind == "external_sale"
        else "merchant_stock_adjustment",
        "platform_payment_created": False,
        "commission_minor": 0,
    }


def move_stock(db, user, ident, body):
    product, variant = owned_variant(db, user, ident)
    payload = body.model_dump(mode="json")
    if body.expected_product_version is None:
        payload.pop(
            "expected_product_version", None
        )  # Retain legacy command fingerprints.
    payload["quantity"] = text(body.quantity)
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    existing = db.execute(
        select(StockMovement).where(
            StockMovement.variant_id == ident,
            StockMovement.command_id == body.command_id,
        )
    ).scalar_one_or_none()
    if existing:
        if existing.fingerprint != fingerprint:
            reject("This command ID was already used with different details", 409)
        return existing
    require_version(product, body.expected_product_version)
    require_version(variant, body.expected_version)
    return _record_stock(db, user, product, variant, body, fingerprint)


def _record_stock(db, user, product, variant, body, fingerprint):
    ident = variant.id
    unit = db.get(Unit, body.unit_id)
    if not unit or unit.variant_id != variant.id or not unit.active:
        reject("Selling unit not found", 404)
    if body.quantity == 0 or (body.kind != "correction" and body.quantity < 0):
        reject("Use a positive quantity, or a signed nonzero correction")
    if body.external_total_minor is not None and body.kind != "external_sale":
        reject("Only an external sale can record a sale amount")
    try:
        delta = converted(body.quantity, unit.base_units_per_unit)
        if product.quantity_kind == "count" and not aligned(delta, Decimal(1)):
            reject("Counted stock requires whole base items")
        if body.kind in {"external_sale", "damage"}:
            delta = -delta
        balance = variant.on_hand_base + delta
        # Revalidate range/scale; never clamp a negative or unrepresentable balance.
        converted(balance, Decimal(1))
        if balance < variant.reserved_base:
            reject("Insufficient unreserved stock", 409)
    except ValueError as exc:
        reject(str(exc))
    row = StockMovement(
        id=uuid4(),
        variant_id=variant.id,
        unit_id=unit.id,
        actor_id=user.id,
        command_id=body.command_id,
        fingerprint=fingerprint,
        kind=body.kind,
        quantity=body.quantity,
        delta_base=delta,
        balance_after=balance,
        reason=body.reason,
        external_total_minor=body.external_total_minor,
    )
    variant.on_hand_base = balance
    variant.version += 1
    product.version += 1
    db.add(row)
    db.flush()
    return row


def update_unit(db, user, ident, body):
    unit = db.get(Unit, ident)
    if not unit:
        reject("Selling unit not found", 404)
    product, variant = owned_variant(db, user, unit.variant_id)
    require_version(variant, body.expected_variant_version)
    unit.active = body.active
    db.flush()
    if product.state == "published":
        validate_publication(db, product)
    variant.version += 1
    product.version += 1
    return unit


def set_availability(db, user, ident, body):
    """Absolute available stock, audited in the same ledger as other corrections."""
    from .schemas import MovementCreate

    product, variant = owned_variant(db, user, ident)
    payload = body.model_dump(mode="json")
    payload["available_quantity"] = text(body.available_quantity)
    fingerprint = hashlib.sha256(
        (
            "listing-availability-v1:"
            + json.dumps(payload, sort_keys=True, separators=(",", ":"))
        ).encode()
    ).hexdigest()
    existing = db.scalar(
        select(StockMovement).where(
            StockMovement.variant_id == ident,
            StockMovement.command_id == body.command_id,
        )
    )
    if existing:
        if existing.fingerprint != fingerprint:
            reject(
                "This stock update was already used for different details. Reload the product before trying again.",
                409,
            )
        return variant, False
    require_version(product, body.expected_product_version)
    require_version(variant, body.expected_version)
    if product.quantity_kind == "count" and not aligned(
        body.available_quantity, Decimal(1)
    ):
        reject("Please enter a whole number of items, using zero or more.")
    delta = body.available_quantity - (variant.on_hand_base - variant.reserved_base)
    if delta == 0:
        return variant, False
    candidates = db.scalars(
        select(Unit)
        .where(
            Unit.variant_id == ident,
            Unit.active.is_(True),
        )
        .order_by((Unit.base_units_per_unit == 1).desc(), Unit.id)
    ).all()
    for unit in candidates:
        scaled = Fraction(delta) / Fraction(unit.base_units_per_unit) * 1_000_000
        if scaled.denominator != 1 or abs(scaled.numerator) > MAX_QUANTITY * 1_000_000:
            continue
        quantity = Decimal(scaled.numerator) / Decimal(1_000_000)
        command = MovementCreate(
            command_id=body.command_id,
            unit_id=unit.id,
            kind="correction",
            quantity=quantity,
            reason="Available quantity updated from product listing",
        )
        _record_stock(db, user, product, variant, command, fingerprint)
        return variant, True
    reject(
        "That quantity doesn't match this product's selling units. Enter an amount supported by its selling units."
    )
