"""Cookie-authorized merchant catalog and allowlisted public DTOs."""

from uuid import UUID
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user
from . import service
from .observability import observed
from .models import CatalogProduct, StockMovement
from .schemas import (
    ProductCreate,
    ProductUpdate,
    VariantCreate,
    VariantUpdate,
    UnitCreate,
    MovementCreate,
    UnitUpdate,
    AvailabilityUpdate,
    Positive,
)

router = APIRouter(prefix="/api/v1/catalog", tags=["Catalog and inventory"])


@router.get("/seo/stores")
def public_store_inventory(
    response: Response,
    page: int = Query(1, ge=1, le=50_000),
    size: int = Query(1000, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """Bounded public identities, matching storefront visibility, with no owner data."""
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    visible = (Store.deleted_at.is_(None), Store.store_status != StoreStatus.SUSPENDED)
    total = db.scalar(select(func.count()).select_from(Store).where(*visible))
    rows = db.execute(
        select(Store.id, Store.slug)
        .where(*visible)
        .order_by(Store.id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return {
        "items": [{"id": str(row.id), "slug": row.slug} for row in rows],
        "total": total,
        "page": page,
        "size": size,
    }


@router.get("/seo/products")
def public_product_inventory(
    response: Response,
    page: int = Query(1, ge=1, le=50_000),
    size: int = Query(1000, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    visible = (
        CatalogProduct.state == "published",
        Store.deleted_at.is_(None),
        Store.store_status == StoreStatus.ACTIVE,
    )
    query = (
        select(CatalogProduct.id)
        .join(Store, Store.id == CatalogProduct.store_id)
        .where(*visible)
    )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(CatalogProduct.id).offset((page - 1) * size).limit(size)
    ).all()
    return {
        "items": [{"id": str(ident)} for ident in rows],
        "total": total,
        "page": page,
        "size": size,
    }


@router.get("/stores")
def public_stores(
    q: str | None = Query(None, min_length=2, max_length=100),
    size: int = Query(20, ge=1, le=20),
    db: Session = Depends(get_db),
):
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    if q is not None and len(q.strip()) < 2:
        rows = []
    else:
        stmt = (
            select(Store.id, Store.store_name, Store.location)
            .where(
                Store.deleted_at.is_(None),
                Store.store_status == StoreStatus.ACTIVE,
            )
            .order_by(Store.store_name, Store.id)
            .limit(size)
        )
        if q is not None:
            stmt = stmt.where(Store.store_name.icontains(q.strip(), autoescape=True))
        rows = db.execute(stmt)
    return {
        "items": [
            {"id": str(row.id), "name": row.store_name, "location": row.location}
            for row in rows
        ]
    }


@router.get("/merchant/products")
def merchant_products(
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    q: str = Query("", max_length=120),
    state: str | None = Query(None, pattern=r"^(draft|published|archived)$"),
    low_stock: bool = Query(False),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from sqlalchemy import exists, or_
    from .models import CatalogVariant

    store = service.owned_store(db, user)
    stmt = select(CatalogProduct).where(CatalogProduct.store_id == store.id)
    if state:
        stmt = stmt.where(CatalogProduct.state == state)
    term = q.strip()
    if term:
        pattern = f"%{term}%"
        sku_match = exists(
            select(CatalogVariant.id).where(
                CatalogVariant.product_id == CatalogProduct.id,
                CatalogVariant.sku.ilike(pattern),
            )
        )
        stmt = stmt.where(
            or_(
                CatalogProduct.name.ilike(pattern),
                CatalogProduct.category.ilike(pattern),
                sku_match,
            )
        )
    if low_stock:
        low_match = exists(
            select(CatalogVariant.id).where(
                CatalogVariant.product_id == CatalogProduct.id,
                CatalogVariant.active.is_(True),
                (CatalogVariant.on_hand_base - CatalogVariant.reserved_base) < 5,
            )
        )
        stmt = stmt.where(low_match)
    rows = list(
        db.execute(
            stmt.order_by(CatalogProduct.created_at.desc(), CatalogProduct.id)
            .offset((page - 1) * size)
            .limit(size)
        ).scalars()
    )
    return {
        "items": service.product_dicts(db, rows, private=True),
        "page": page,
        "size": size,
    }


@router.get("/merchant/products/{ident}")
def merchant_product(
    ident: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    return service.product_dict(
        db, service.owned_product(db, user, ident), private=True
    )


@router.post("/merchant/products", status_code=201)
@observed("catalog.write")
def create(
    body: ProductCreate, user=Depends(current_user), db: Session = Depends(get_db)
):
    product = service.create_product(db, user, body)
    result = service.product_dict(db, product, private=True)
    db.commit()
    return result


@router.patch("/merchant/products/{ident}")
@observed("catalog.write")
def update(
    ident: UUID,
    body: ProductUpdate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    product = service.update_product(db, user, ident, body)
    result = service.product_dict(db, product, private=True)
    db.commit()
    return result


@router.post("/merchant/products/{ident}/variants", status_code=201)
@observed("catalog.write")
def add_variant(
    ident: UUID,
    body: VariantCreate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    variant = service.add_variant(db, user, ident, body)
    product = db.get(CatalogProduct, ident)
    result = service.variant_dict(db, product, variant, private=True)
    result["product_version"] = product.version
    db.commit()
    return result


@router.patch("/merchant/variants/{ident}")
@observed("catalog.write")
def update_variant(
    ident: UUID,
    body: VariantUpdate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    variant = service.update_variant(db, user, ident, body)
    product = db.get(CatalogProduct, variant.product_id)
    result = service.variant_dict(db, product, variant, private=True)
    result["product_version"] = product.version
    db.commit()
    return result


@router.post("/merchant/variants/{ident}/units", status_code=201)
@observed("catalog.write")
def add_unit(
    ident: UUID,
    body: UnitCreate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.unit_dict(service.add_unit(db, user, ident, body))
    db.commit()
    return result


@router.post("/merchant/variants/{ident}/movements", status_code=201)
@observed("catalog.stock")
def move(
    ident: UUID,
    body: MovementCreate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.movement_dict(service.move_stock(db, user, ident, body))
    db.commit()
    return result


@router.get("/merchant/variants/{ident}/movements")
def history(
    ident: UUID,
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    service.owned_variant(db, user, ident)
    rows = db.execute(
        select(StockMovement)
        .where(StockMovement.variant_id == ident)
        .order_by(StockMovement.created_at.desc(), StockMovement.id)
        .offset((page - 1) * size)
        .limit(size)
    ).scalars()
    return {
        "items": [service.movement_dict(row) for row in rows],
        "page": page,
        "size": size,
    }


@router.get("/products")
def products(
    response: Response,
    store_id: UUID | None = None,
    page: int = Query(1, ge=1, le=500),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    return {
        "items": service.public_list(db, store_id=store_id, page=page, size=size),
        "page": page,
        "size": size,
    }


@router.get("/products/{ident}")
def product(ident: UUID, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return service.product_dict(db, service.public_product(db, ident))


@router.get("/products/{ident}/quote")
@observed("catalog.quote")
def quote(
    ident: UUID,
    response: Response,
    variant_id: UUID,
    unit_id: UUID,
    quantity: Positive,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store, private"
    return service.quote(db, ident, variant_id, unit_id, quantity)


@router.patch("/merchant/units/{ident}")
@observed("catalog.write")
def update_unit(
    ident: UUID,
    body: UnitUpdate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.unit_dict(service.update_unit(db, user, ident, body))
    db.commit()
    return result


@router.post("/merchant/variants/{ident}/availability")
@observed("catalog.stock")
def set_availability(
    ident: UUID,
    body: AvailabilityUpdate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    variant, changed = service.set_availability(db, user, ident, body)
    product = db.get(CatalogProduct, variant.product_id)
    result = service.variant_dict(db, product, variant, private=True)
    result.update(product_version=product.version, stock_adjusted=changed)
    db.commit()
    return result
