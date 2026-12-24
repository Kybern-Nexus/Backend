"""Bounded discovery queries; current DB state filters stale/unpublished hits."""

from uuid import UUID
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.infrastructure.identity.limiting import EndpointRateLimit
from api.modules.catalog import service
from api.modules.catalog.models import CatalogProduct
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .adapter import Elasticsearch, SearchUnavailable, shared_elasticsearch

_DEFAULT_ES = Elasticsearch
from .pipeline import alias
from .models import SearchState

router = APIRouter(prefix="/api/v1/search", tags=["Public discovery"])
search_limit = EndpointRateLimit(per_ip=180, per_actor=120, scope="search")


@router.get("/products", dependencies=[Depends(search_limit)])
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
        adapter = (
            shared_elasticsearch(settings)
            if Elasticsearch is _DEFAULT_ES
            else Elasticsearch(settings)
        )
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
    ordered_hits = []
    for hit in hits:
        # Re-hydrate from authority: an old index is never permission to show a
        # draft/suspended store, stale price, arbitrary _source or another store.
        try:
            ident = UUID(hit["_source"]["id"])
            revision = int(hit["_source"]["revision"])
        except (KeyError, TypeError, ValueError):
            continue
        ordered_hits.append((ident, revision))
    items = []
    if ordered_hits:
        hit_ids = [ident for ident, _ in ordered_hits]
        products_by_id = {
            p.id: p
            for p in db.scalars(
                select(CatalogProduct)
                .join(Store, Store.id == CatalogProduct.store_id)
                .where(
                    CatalogProduct.id.in_(hit_ids),
                    CatalogProduct.state == "published",
                    Store.deleted_at.is_(None),
                    Store.store_status == StoreStatus.ACTIVE,
                )
            )
        }
        states_by_id = {
            s.product_id: s
            for s in db.scalars(
                select(SearchState).where(SearchState.product_id.in_(hit_ids))
            )
        }
        matched = []
        for ident, revision in ordered_hits:
            product = products_by_id.get(ident)
            state = states_by_id.get(ident)
            if not product or not state or state.revision != revision:
                continue
            if store_id and product.store_id != store_id:
                continue
            if category and product.category != category:
                continue
            matched.append(product)
        items = service.product_dicts(db, matched)
    return {
        "items": items,
        "page": page,
        "size": size,
        "consistency": "eventual",
        "scope": str(store_id) if store_id else "marketplace",
    }


@router.get("/suggest", dependencies=[Depends(search_limit)])
def suggest(
    q: str = Query("", max_length=100),
    limit: int = Query(8, ge=1, le=20),
    db: Session = Depends(get_db),
):
    term = q.strip()
    if len(term) < 2:
        return {"suggestions": [], "stores": [], "categories": []}
    pattern = f"%{term}%"
    product_names = list(
        db.scalars(
            select(CatalogProduct.name)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(
                CatalogProduct.state == "published",
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
                CatalogProduct.name.ilike(pattern),
            )
            .distinct()
            .limit(limit)
        )
    )
    categories = list(
        db.scalars(
            select(CatalogProduct.category)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(
                CatalogProduct.state == "published",
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
                CatalogProduct.category.ilike(pattern),
            )
            .distinct()
            .limit(5)
        )
    )
    stores = [
        {"id": str(s.id), "name": s.store_name, "slug": s.slug}
        for s in db.scalars(
            select(Store)
            .where(
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
                Store.store_name.ilike(pattern),
            )
            .limit(5)
        )
    ]
    return {
        "suggestions": product_names,
        "categories": categories,
        "stores": stores,
    }
