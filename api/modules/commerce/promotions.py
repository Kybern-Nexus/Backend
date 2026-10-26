"""Merchant authority and exact buyer-owned preview, not payment authorization."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from fastapi import HTTPException
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct
from .promotion_models import PromotionSettings
from .promotion_schemas import Promotion
from .allocation import allocate_discount, item_commission
from .benefits import merchant_status
from .fulfilment import merchant_store


def defaults():
    return Promotion().model_dump(mode="json")


def read(db, user):
    store = merchant_store(db, user)
    row = db.get(PromotionSettings, store.id)
    terms = Promotion.model_validate(row.config if row else defaults())
    selected = (
        list(
            db.scalars(
                select(CatalogProduct).where(
                    CatalogProduct.store_id == store.id,
                    CatalogProduct.id.in_(terms.product_ids),
                )
            )
        )
        if terms.product_ids
        else []
    )
    return {
        "store_name": store.store_name,
        "revision": row.revision if row else 0,
        "terms": terms.model_dump(mode="json"),
        "selected_products": [
            {"id": str(product.id), "name": product.name, "state": product.state}
            for product in selected
        ],
    }


def update(db, user, body):
    store = merchant_store(db, user)
    value = body.model_dump(mode="json", exclude={"expected_revision"})
    if body.enabled and body.ends_at and body.ends_at <= utcnow():
        raise HTTPException(422, "Choose a future promotion end or disable it")
    if body.product_ids:
        found = set(
            db.scalars(
                select(CatalogProduct.id).where(
                    CatalogProduct.store_id == store.id,
                    CatalogProduct.id.in_(body.product_ids),
                    CatalogProduct.state != "archived",
                )
            )
        )
        if found != set(body.product_ids):
            raise HTTPException(422, "Choose current products belonging to your store")
    db.execute(
        insert(PromotionSettings)
        .values(store_id=store.id, revision=0, config=defaults())
        .on_conflict_do_nothing()
    )
    row = db.scalar(
        select(PromotionSettings)
        .where(PromotionSettings.store_id == store.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row.config == value:
        return read(db, user)
    if row.revision != body.expected_revision:
        raise HTTPException(409, "Promotion changed. Refresh before saving")
    row.config = value
    row.revision += 1
    db.flush()
    return read(db, user)


def preview(db, store, items, *, at=None, lock=False):
    now = at or utcnow()
    query = select(PromotionSettings).where(PromotionSettings.store_id == store.id)
    if lock:
        query = query.with_for_update(read=True).execution_options(
            populate_existing=True
        )
    row = db.scalar(query)
    if not row:
        return None
    terms = Promotion.model_validate(row.config)
    if (
        not terms.enabled
        or (terms.starts_at and now < terms.starts_at)
        or (terms.ends_at and now >= terms.ends_at)
    ):
        return None
    allowed = {str(v) for v in terms.product_ids}
    eligible = frozenset(
        i["key"]
        for i in items
        if (terms.scope == "all" or i["product_id"] in allowed)
        and (terms.include_negotiated or not i.get("agreement_id"))
    )
    if not eligible:
        return None
    result = {
        "revision": row.revision,
        "title": terms.title,
        "discount_minor": terms.discount_minor,
        "ends_at": terms.ends_at.isoformat() if terms.ends_at else None,
        "status": "review_only",
        "fee_validation": "pending_provider_quote",
    }
    if any(i["total_minor"] is None for i in items):
        return {
            **result,
            "status": "unavailable",
            "message": "Refresh unavailable selections before using this promotion.",
        }
    try:
        discounts = allocate_discount(
            terms.discount_minor,
            {i["key"]: i["total_minor"] for i in items},
            eligible_keys=eligible,
        )
    except ValueError:
        return {
            **result,
            "status": "unavailable",
            "message": "This promotion exceeds the eligible goods amount.",
        }
    try:
        benefit = merchant_status(db, store.owner_id, at=now)
    except HTTPException:
        return {
            **result,
            "status": "unavailable",
            "message": "This store promotion needs confirmation.",
        }
    known = benefit["status"] in {
        "not_on_verified_waitlist",
        "not_eligible",
        "waiver_active",
        "waiver_expired",
    }
    if known and any(
        i["total_minor"] - discounts[i["key"]]
        < item_commission(i["total_minor"], waiver_eligible=benefit["waiver_active"])
        for i in items
    ):
        return {
            **result,
            "status": "unavailable",
            "message": "This promotion cannot cover the sale charges.",
        }
    return {
        **result,
        "discounts": discounts,
        "paid_merchandise_minor": sum(i["total_minor"] for i in items)
        - terms.discount_minor,
    }
