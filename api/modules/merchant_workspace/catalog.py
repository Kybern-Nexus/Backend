"""Whole-store catalog totals, independent of inventory-list pagination."""

from api.modules.catalog.observability import observed
from decimal import Decimal
from sqlalchemy import select, func
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.catalog.service import owned_store
from api.modules.catalog.precision import text

LOW_STOCK = Decimal("5")


@observed("merchant.workspace.catalog")
def summary(db, user):
    store = owned_store(db, user)
    counts = dict(
        db.execute(
            select(CatalogProduct.state, func.count())
            .where(CatalogProduct.store_id == store.id)
            .group_by(CatalogProduct.state)
        ).all()
    )
    available = CatalogVariant.on_hand_base - CatalogVariant.reserved_base
    scope = (
        CatalogProduct.store_id == store.id,
        CatalogProduct.state != "archived",
        CatalogVariant.active.is_(True),
        available < LOW_STOCK,
    )
    low_count = db.scalar(
        select(func.count())
        .select_from(CatalogVariant)
        .join(CatalogProduct, CatalogProduct.id == CatalogVariant.product_id)
        .where(*scope)
    )
    rows = db.execute(
        select(
            CatalogProduct.id,
            CatalogProduct.name,
            CatalogProduct.base_unit,
            CatalogVariant.sku,
            CatalogVariant.attributes,
            available.label("available"),
        )
        .join(CatalogVariant, CatalogVariant.product_id == CatalogProduct.id)
        .where(*scope)
        .order_by(available, CatalogProduct.name, CatalogProduct.id, CatalogVariant.id)
        .limit(4)
    )
    return {
        "store_name": store.store_name,
        "published": counts.get("published", 0),
        "drafts": counts.get("draft", 0),
        "archived": counts.get("archived", 0),
        "total": counts.get("published", 0) + counts.get("draft", 0),
        "low_stock_count": low_count,
        "low_stock_threshold_base": text(LOW_STOCK),
        "low_stock_preview": [
            {
                "productId": str(r.id),
                "productName": r.name,
                "sku": r.sku,
                "variantName": " · ".join(str(v) for v in r.attributes.values())
                or "Standard",
                "availableCount": text(r.available),
                "baseUnit": r.base_unit,
            }
            for r in rows
        ],
    }
