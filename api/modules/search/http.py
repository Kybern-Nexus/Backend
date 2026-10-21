"""Bounded discovery queries; current DB state filters stale/unpublished hits."""

from uuid import UUID
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.modules.catalog import service
from api.modules.catalog.models import CatalogProduct
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .adapter import Elasticsearch, SearchUnavailable
from .pipeline import alias
from .models import SearchState

router = APIRouter(prefix="/api/v1/search", tags=["Public discovery"])


@router.get("/products")
def products(
    q: str = Query("", max_length=100),
    store_id: UUID | None = None,
    category: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=100),
    size: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    adapter = None
    try:
        adapter = Elasticsearch(settings)
        hits = adapter.search(alias(), q, store_id, category, (page - 1) * size, size)
    except SearchUnavailable:
        raise HTTPException(
            503,
            "Search temporarily unavailable",
            headers={"Retry-After": "5", "Cache-Control": "no-store"},
        ) from None
    finally:
        if adapter:
            adapter.close()
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    items = []
    for hit in hits:
        # Re-hydrate from authority: an old index is never permission to show a
        # draft/suspended store, stale price, arbitrary _source or another store.
        try:
            ident = UUID(hit["_source"]["id"])
            revision = int(hit["_source"]["revision"])
        except (KeyError, TypeError, ValueError):
            continue
        product = db.execute(
            select(CatalogProduct)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(
                CatalogProduct.id == ident,
                CatalogProduct.state == "published",
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
            )
        ).scalar_one_or_none()
        state = db.get(SearchState, ident)
        if not product or not state or state.revision != revision:
            continue
        if store_id and product.store_id != store_id:
            continue
        if category and product.category != category:
            continue
        items.append(service.product_dict(db, product))
    return {
        "items": items,
        "page": page,
        "size": size,
        "consistency": "eventual",
        "scope": str(store_id) if store_id else "marketplace",
    }
