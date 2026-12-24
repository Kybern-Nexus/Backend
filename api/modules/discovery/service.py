"""Discovery uses only explicit preferences and bounded product interaction signals."""

from collections import defaultdict
from datetime import timedelta
from math import cos, radians, degrees, asin, sin
from typing import get_args
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select, delete, case, func, or_, and_
from sqlalchemy.dialects.postgresql import insert
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce.fulfilment_schemas import State
from api.modules.search.adapter import (
    Elasticsearch,
    SearchUnavailable,
    shared_elasticsearch,
)

_DEFAULT_ES = Elasticsearch
from api.modules.search.pipeline import alias
from api.modules.search.models import SearchState
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from api.v1.utils.config import settings
from .models import DiscoveryPreferences, DiscoverySignal
from .schemas import Preferences, Scope
from .locations import state_text_pattern

SIGNAL_LIMIT = 100
SIGNAL_DAYS = 30
SEARCH_STORE_LIMIT = 2000
PRIVATE = {"Cache-Control": "no-store, private", "Vary": "Cookie, Origin"}


def reject(message, code=409):
    raise HTTPException(code, message, headers=PRIVATE)


def defaults():
    return Preferences().model_dump(mode="json")


def preferences(db, user_id):
    row = db.get(DiscoveryPreferences, user_id)
    return (
        {
            "revision": row.revision,
            **Preferences.model_validate(row.config).model_dump(mode="json"),
        }
        if row
        else {"revision": 0, **defaults()}
    )


def locked_preferences(db, user_id):
    db.execute(
        insert(DiscoveryPreferences)
        .values(user_id=user_id, revision=0, config=defaults())
        .on_conflict_do_nothing()
    )
    return db.scalar(
        select(DiscoveryPreferences)
        .where(DiscoveryPreferences.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def update_preferences(db, user_id, body):
    row = locked_preferences(db, user_id)
    value = body.model_dump(mode="json", exclude={"expected_revision"})
    if row.config == value:
        return preferences(db, user_id)
    if row.revision != body.expected_revision:
        reject("Your discovery preferences changed. Refresh before saving.")
    row.config = value
    row.revision += 1
    # Turning learning off also removes the interactions previously retained.
    if not value["personalization_enabled"]:
        db.execute(delete(DiscoverySignal).where(DiscoverySignal.user_id == user_id))
    db.flush()
    return preferences(db, user_id)


def reset_preferences(db, user_id, expected_revision):
    row = locked_preferences(db, user_id)
    if row.revision != expected_revision:
        reject("Your discovery preferences changed. Refresh before resetting.")
    row.config = defaults()
    row.revision += 1
    db.execute(delete(DiscoverySignal).where(DiscoverySignal.user_id == user_id))
    db.flush()
    return preferences(db, user_id)


def record_signal(db, user_id, body):
    row = locked_preferences(db, user_id)
    if not row.config.get("personalization_enabled", False):
        return {"recorded": False, "reason": "personalization_disabled"}
    catalog.public_product(db, body.product_id)
    now = utcnow()
    db.execute(
        delete(DiscoverySignal).where(
            DiscoverySignal.user_id == user_id,
            DiscoverySignal.updated_at < now - timedelta(days=SIGNAL_DAYS),
        )
    )
    db.execute(
        insert(DiscoverySignal)
        .values(
            user_id=user_id, product_id=body.product_id, kind=body.kind, updated_at=now
        )
        .on_conflict_do_update(
            index_elements=["user_id", "product_id", "kind"], set_={"updated_at": now}
        )
    )
    extras = list(
        db.scalars(
            select(DiscoverySignal)
            .where(DiscoverySignal.user_id == user_id)
            .order_by(
                DiscoverySignal.updated_at.desc(),
                DiscoverySignal.product_id,
                DiscoverySignal.kind,
            )
            .offset(SIGNAL_LIMIT)
        )
    )
    for extra in extras:
        db.delete(extra)
    db.flush()
    return {"recorded": True}


def merchant_location(db, user):
    store = catalog.owned_store(db, user)
    return {
        "store_name": store.store_name,
        "state": store.discovery_state,
        "latitude": store.latitude,
        "longitude": store.longitude,
    }


def update_merchant_location(db, user, body):
    store = catalog.owned_store(db, user)
    store.discovery_state = body.state
    store.latitude, store.longitude = body.latitude, body.longitude
    db.flush()
    return merchant_location(db, user)


def visible_stores():
    return [Store.deleted_at.is_(None), Store.store_status == StoreStatus.ACTIVE]


def options(db):
    categories = list(
        db.scalars(
            select(CatalogProduct.category)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(CatalogProduct.state == "published", *visible_stores())
            .distinct()
            .order_by(CatalogProduct.category)
            .limit(200)
        )
    )
    locations = list(
        db.scalars(
            select(Store.location)
            .where(*visible_stores())
            .distinct()
            .order_by(Store.location)
            .limit(200)
        )
    )
    return {
        "categories": categories,
        "locations": locations,
        "states": list(get_args(State)),
    }


def scope_conditions(scope):
    conditions = []
    if scope.state:
        state = str(scope.state).strip()
        label = func.concat_ws(" ", Store.location, Store.address)
        others = [
            label.op("~*")(state_text_pattern(name))
            for name in get_args(State)
            if name != state
        ]
        fallback = and_(
            Store.discovery_state.is_(None),
            label.op("~*")(state_text_pattern(state)),
            ~or_(*others),
        )
        conditions.append(
            or_(func.lower(Store.discovery_state) == state.lower(), fallback)
        )
    if scope.location:
        # A chosen merchant label stays exact. '%'/'_' are literal user text,
        # and similarly named places never silently expand a selected locality.
        conditions.append(func.lower(Store.location) == scope.location.lower())
    if scope.latitude is not None:
        latitude, longitude, radius = scope.latitude, scope.longitude, scope.radius_km
        lat_delta = degrees(radius / 6371)
        reaches_pole = latitude - lat_delta <= -90 or latitude + lat_delta >= 90
        lon_delta = (
            180
            if reaches_pole
            else degrees(
                asin(min(1, sin(radius / 6371) / max(cos(radians(latitude)), 0.000001)))
            )
        )
        coord_bounds = [
            Store.latitude.is_not(None),
            Store.longitude.is_not(None),
            Store.latitude.between(
                max(-90, latitude - lat_delta), min(90, latitude + lat_delta)
            ),
        ]
        if lon_delta < 180:
            low, high = longitude - lon_delta, longitude + lon_delta
            if low < -180:
                coord_bounds.append(
                    or_(Store.longitude >= low + 360, Store.longitude <= high)
                )
            elif high > 180:
                coord_bounds.append(
                    or_(Store.longitude >= low, Store.longitude <= high - 360)
                )
            else:
                coord_bounds.append(Store.longitude.between(low, high))

        haversine = func.power(
            func.sin(func.radians(Store.latitude - latitude) / 2), 2
        ) + cos(radians(latitude)) * func.cos(
            func.radians(Store.latitude)
        ) * func.power(func.sin(func.radians(Store.longitude - longitude) / 2), 2)
        distance = 12742 * func.asin(
            func.sqrt(func.least(1.0, func.greatest(0.0, haversine)))
        )
        # A requested radius admits only actual stored coordinates. City/state
        # aliases are useful for state filters, never a substitute for a pin.
        conditions.append(and_(*coord_bounds, distance <= radius))
    return conditions


def affinity(db, user_id, chosen):
    weights = defaultdict(int)
    for interest in chosen:
        weights[interest.casefold()] = 20
    if user_id:
        cutoff = utcnow() - timedelta(days=SIGNAL_DAYS)
        rows = db.execute(
            select(CatalogProduct.category, DiscoverySignal.kind)
            .join(DiscoverySignal, DiscoverySignal.product_id == CatalogProduct.id)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(
                DiscoverySignal.user_id == user_id,
                DiscoverySignal.updated_at >= cutoff,
                CatalogProduct.state == "published",
                *visible_stores(),
            )
            .order_by(DiscoverySignal.updated_at.desc())
            .limit(SIGNAL_LIMIT)
        )
        learned = defaultdict(int)
        for category, kind in rows:
            key = category.casefold()
            learned[key] = min(
                12, learned[key] + {"view": 1, "like": 2, "save": 3}[kind]
            )
        for key, score in learned.items():
            weights[key] += score
    return dict(weights)


_CATEGORY_ALIASES = {
    "fashion": ("fashion",),
    "home & living": ("home & living", "home", "living"),
    "electronics": ("electronics",),
    "food & groceries": ("food & groceries", "food", "grocer"),
    "beauty": ("beauty",),
    "books & more": ("books & more", "book"),
}


def _category_prefixes(category: str) -> tuple[str, ...]:
    key = category.strip().lower()
    return _CATEGORY_ALIASES.get(key, (key,))


def feed(
    db,
    *,
    user_id=None,
    mode="latest",
    q="",
    category=None,
    store_id=None,
    page=1,
    size=20,
    explicit_scope=None,
    interests=None,
    personalization_enabled=None,
):
    saved = (
        preferences(db, user_id)
        if user_id and not store_id
        else {"revision": 0, **defaults()}
    )
    scope = explicit_scope or Scope.model_validate(
        {k: saved[k] for k in Scope.model_fields}
    )
    enabled = (
        saved["personalization_enabled"]
        if personalization_enabled is None
        else personalization_enabled
    )
    chosen = (
        saved["interests"]
        if interests is None
        else Preferences(interests=interests).interests
    )
    personalized = bool(mode == "for_you" and enabled and not store_id)
    weights = affinity(db, user_id, chosen) if personalized else {}
    filters = [
        CatalogProduct.state == "published",
        *visible_stores(),
        *scope_conditions(scope),
    ]
    if store_id:
        filters.append(Store.id == store_id)
    if category:
        if ">" in category:
            filters.append(CatalogProduct.category == category)
        else:
            prefixes = _category_prefixes(category)
            filters.append(
                or_(
                    CatalogProduct.category == category,
                    *[func.lower(CatalogProduct.category).startswith(p) for p in prefixes],
                )
            )
    base = (
        select(CatalogProduct)
        .join(Store, Store.id == CatalogProduct.store_id)
        .where(*filters)
    )
    if q.strip():
        items = search(
            db, base, scope, q.strip(), category, store_id, weights, page, size
        )
        consistency = "eventual"
    else:
        if store_id or mode == "latest":
            order = [CatalogProduct.created_at.desc(), CatalogProduct.id]
        else:
            store_rank = func.row_number().over(
                partition_by=CatalogProduct.store_id,
                order_by=(CatalogProduct.created_at.desc(), CatalogProduct.id),
            )
            order = [
                store_rank.asc(),
                CatalogProduct.created_at.desc(),
                CatalogProduct.id,
            ]
        if weights:
            rank = case(
                *[
                    (func.lower(CatalogProduct.category) == name, score)
                    for name, score in weights.items()
                ],
                else_=0,
            )
            order.insert(0, rank.desc())
        rows = list(
            db.scalars(base.order_by(*order).offset((page - 1) * size).limit(size))
        )
        items = catalog.product_dicts(db, rows)
        consistency = "current"
    return {
        "items": items,
        "page": page,
        "size": size,
        "mode": mode,
        "ordering": "relevance"
        if q.strip()
        else "personalized"
        if weights
        else "diverse"
        if mode == "for_you" and not store_id
        else "latest",
        "scope": str(store_id) if store_id else "marketplace",
        "personalized": personalized and bool(weights),
        "consistency": consistency,
    }


def search(db, base, scope, q, category, store_id, weights, page, size):
    # ES performs textual matching. Location/geodistance is evaluated against
    # authoritative merchant facts first; only those store IDs enter its filter.
    filters = [{"term": {"visible": True}}]
    scoped = bool(
        store_id or scope.state or scope.location or scope.latitude is not None
    )
    if scoped:
        query = select(Store.id).where(*visible_stores(), *scope_conditions(scope))
        if store_id:
            query = query.where(Store.id == store_id)
        ids = list(db.scalars(query.order_by(Store.id).limit(SEARCH_STORE_LIMIT + 1)))
        if not ids:
            return []
        if len(ids) > SEARCH_STORE_LIMIT:
            reject("Choose a smaller location area before searching.", 422)
        filters.append({"terms": {"store_id": [str(ident) for ident in ids]}})
    if category:
        if ">" in category:
            filters.append({"term": {"category": category}})
        else:
            prefixes = _category_prefixes(category)
            filters.append(
                {
                    "bool": {
                        "should": [
                            {"term": {"category": category}},
                            *[
                                {"wildcard": {"category": {"value": f"{p}*", "case_insensitive": True}}}
                                for p in prefixes
                            ],
                        ],
                        "minimum_should_match": 1,
                    }
                }
            )
    tokens = [t for t in q.split() if len(t) >= 3][:5]
    should_clauses = [
        {
            "multi_match": {
                "query": q,
                "fields": [
                    "name^4",
                    "description",
                    "store_name^1.5",
                    "store_location",
                ],
                "type": "best_fields",
                "fuzziness": "AUTO",
                "prefix_length": 1,
                "boost": 3,
            }
        },
        {
            "multi_match": {
                "query": q,
                "fields": [
                    "name^3",
                    "description",
                    "store_name",
                ],
                "type": "phrase_prefix",
                "boost": 2,
            }
        },
        *(
            [
                {
                    "wildcard": {
                        "category": {
                            "value": f"*{token}*",
                            "case_insensitive": True,
                            "boost": 1.5,
                        }
                    }
                }
                for token in tokens
            ]
        ),
    ]
    query = {
        "bool": {
            "filter": filters,
            "should": should_clauses,
            "minimum_should_match": 1,
        }
    }
    if weights:
        # Explicit category strings never become client-supplied DSL or weights.
        # Stored catalog categories retain case, so resolve exact public labels.
        categories = list(
            db.scalars(
                select(CatalogProduct.category)
                .join(Store, Store.id == CatalogProduct.store_id)
                .where(CatalogProduct.state == "published", *visible_stores())
                .distinct()
                .limit(1000)
            )
        )
        functions = [
            {
                "filter": {"term": {"category": name}},
                "weight": min(weights[name.casefold()], 32),
            }
            for name in categories
            if name.casefold() in weights
        ]
        if functions:
            query = {
                "function_score": {
                    "query": query,
                    "functions": functions,
                    "score_mode": "sum",
                    "boost_mode": "sum",
                }
            }
    adapter = None
    try:
        adapter = (
            shared_elasticsearch(settings)
            if Elasticsearch is _DEFAULT_ES
            else Elasticsearch(settings)
        )
        hits = adapter.request(
            "POST",
            alias() + "/_search",
            body={
                "from": (page - 1) * size,
                "size": size,
                "track_total_hits": False,
                "_source": ["id", "revision"],
                "query": query,
                "sort": [{"_score": "desc"}, {"id": "asc"}],
            },
        ).json()["hits"]["hits"]
    except (SearchUnavailable, KeyError, TypeError, ValueError):
        raise HTTPException(
            503,
            "Search temporarily unavailable",
            headers={**PRIVATE, "Retry-After": "5"},
        ) from None
    finally:
        if adapter:
            adapter.close()
    ordered_hits = []
    for hit in hits:
        try:
            ident = UUID(hit["_source"]["id"])
            revision = int(hit["_source"]["revision"])
        except (KeyError, TypeError, ValueError):
            continue
        ordered_hits.append((ident, revision))
    if not ordered_hits:
        return []
    hit_ids = [ident for ident, _ in ordered_hits]
    products_by_id = {
        p.id: p for p in db.scalars(base.where(CatalogProduct.id.in_(hit_ids)))
    }
    states_by_id = {
        s.product_id: s
        for s in db.scalars(
            select(SearchState).where(SearchState.product_id.in_(hit_ids))
        )
    }
    matched_products = []
    for ident, revision in ordered_hits:
        product = products_by_id.get(ident)
        state = states_by_id.get(ident)
        if product and state and state.revision == revision:
            matched_products.append(product)
    return catalog.product_dicts(db, matched_products)
