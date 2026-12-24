"""Cookie/CSRF-owned idempotent likes/saves; public counts never expose participants."""

from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, PRIVATE
from api.modules.catalog.models import CatalogProduct
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from api.v1.database.db import get_db
from .models import ProductEngagement as Engagement

router = APIRouter(prefix="/api/v1/engagement", tags=["Product engagement"])
Kind = Literal["like", "save"]


def visible():
    return (
        CatalogProduct.state == "published",
        Store.deleted_at.is_(None),
        Store.store_status == StoreStatus.ACTIVE,
    )


def product(db, product_id):
    value = db.scalar(
        select(CatalogProduct.id)
        .join(Store, Store.id == CatalogProduct.store_id)
        .where(CatalogProduct.id == product_id, *visible())
    )
    if value is None:
        raise HTTPException(404, "Product unavailable")


@router.get("/products/{product_id}/likes")
def count(product_id: UUID, db: Session = Depends(get_db)):
    product(db, product_id)
    return {
        "like_count": db.scalar(
            select(func.count())
            .select_from(Engagement)
            .where(Engagement.product_id == product_id, Engagement.kind == "like")
        )
    }


@router.get("/me")
def mine(
    response: Response,
    kind: Kind,
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    rows = list(
        db.execute(
            select(Engagement.product_id, CatalogProduct, Store.store_name)
            .join(CatalogProduct, CatalogProduct.id == Engagement.product_id)
            .join(Store, Store.id == CatalogProduct.store_id)
            .where(Engagement.user_id == user.id, Engagement.kind == kind, *visible())
            .order_by(Engagement.created_at.desc(), Engagement.product_id)
            .offset((page - 1) * size)
            .limit(size)
        )
    )
    from api.modules.catalog import service as catalog_service

    hydrated = {
        item["id"]: item
        for item in catalog_service.product_dicts(db, [r[1] for r in rows])
    }
    items = []
    for product_id, product_row, store_name in rows:
        pid = str(product_id)
        card = hydrated.get(pid) or {}
        items.append(
            {
                "product_id": pid,
                "name": product_row.name,
                "store_name": store_name,
                "store_id": str(product_row.store_id),
                "category": product_row.category,
                "image_url": card.get("image_url"),
                "asking_price_minor": card.get("asking_price_minor"),
                "currency": card.get("currency", "NGN"),
                "negotiable": card.get("negotiable", False),
                "available": card.get("available", True),
            }
        )
    return {
        "items": items,
        "page": page,
    }


@router.get("/products/{product_id}/me")
def state(
    product_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    product(db, product_id)
    kinds = set(
        db.scalars(
            select(Engagement.kind).where(
                Engagement.user_id == user.id, Engagement.product_id == product_id
            )
        )
    )
    return {"liked": "like" in kinds, "saved": "save" in kinds}


@router.put("/products/{product_id}/{kind}")
def add(
    product_id: UUID,
    kind: Kind,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    product(db, product_id)
    db.execute(
        insert(Engagement)
        .values(user_id=user.id, product_id=product_id, kind=kind)
        .on_conflict_do_nothing()
    )
    # Preserve E-01 learning without trusting stale client consent or losing the
    # signal between a committed like/save and a second browser request.
    from api.modules.discovery.service import record_signal
    from api.modules.discovery.schemas import Signal

    record_signal(db, user.id, Signal(product_id=product_id, kind=kind))
    db.commit()
    response.headers.update(PRIVATE)
    return {"active": True}


@router.delete("/products/{product_id}/{kind}")
def remove(
    product_id: UUID,
    kind: Kind,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    # Removal remains possible after a product is withdrawn; never read another account.
    db.execute(
        delete(Engagement).where(
            Engagement.user_id == user.id,
            Engagement.product_id == product_id,
            Engagement.kind == kind,
        )
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"active": False}
