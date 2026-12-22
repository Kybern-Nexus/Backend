import hashlib
from uuid import UUID, uuid4
from fastapi import (
    APIRouter,
    Depends,
    UploadFile,
    File,
    Form,
    HTTPException,
    Response,
    Query,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user
from api.v1.database.db import get_db
from api.modules.catalog import service as catalog
from api.v1.utils.config import settings
from api.modules.catalog.observability import observed
from .models import MediaAsset, ProductPhoto
from . import service

router = APIRouter(prefix="/api/v1/media", tags=["Public catalog images"])


@router.post("/merchant/store-logo", status_code=201)
@observed("media.transform")
def store_logo(
    file: UploadFile = File(...),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from api.v1.app.store.managers.store_manager import StoreManager
    from api.v1.app.enums.enums import StoreStatus

    store = StoreManager(user).owned(db)
    if store.store_status != StoreStatus.ACTIVE:
        raise HTTPException(409, "Store is unavailable")
    if not service.acquire_transform():
        raise HTTPException(429, "Image processor busy", headers={"Retry-After": "2"})
    try:
        variants = service.transform(file.file.read(settings.MEDIA_MAX_BYTES + 1))
        asset = MediaAsset(id=uuid4(), store_id=store.id, product_id=None)
        service.put(asset.id, variants)
        db.add(asset)
        store.logo_url = service.public_path(asset.id)
        db.commit()
        return {"id": str(asset.id), "url": service.url(asset.id)}
    finally:
        service.processing.release()
        file.file.close()


@router.post("/merchant/products/{ident}", status_code=201)
@observed("media.transform")
def upload(
    ident: UUID,
    file: UploadFile = File(...),
    expected_version: int | None = Form(None, ge=1),
    command_id: UUID | None = Form(None),
    variant_id: UUID | None = Form(None),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    # Authorize before decoding or writing. Never accept client keys/buckets/purposes.
    product = catalog.owned_product(db, user, ident)
    if variant_id is not None:
        from api.modules.catalog.models import CatalogVariant

        variant = db.scalar(
            select(CatalogVariant).where(
                CatalogVariant.id == variant_id,
                CatalogVariant.product_id == product.id,
            )
        )
        if not variant:
            file.file.close()
            raise HTTPException(404, "Product variant not found")
    raw = file.file.read(settings.MEDIA_MAX_BYTES + 1)
    if len(raw) > settings.MEDIA_MAX_BYTES:
        file.file.close()
        raise HTTPException(413, "Image is too large")
    fingerprint = hashlib.sha256(raw).hexdigest()
    if command_id:
        repeated = db.scalar(
            select(MediaAsset).where(
                MediaAsset.product_id == product.id,
                MediaAsset.upload_command_id == command_id,
            )
        )
        if repeated:
            asset = repeated
            if asset.upload_fingerprint != fingerprint:
                raise HTTPException(
                    409, "This upload command was already used for another photo."
                )
            if not asset or asset.state != "public":
                raise HTTPException(409, "This upload was removed. Choose a new photo.")
            existing_photo = db.scalar(
                select(ProductPhoto).where(
                    ProductPhoto.product_id == product.id,
                    ProductPhoto.asset_id == asset.id,
                )
            )
            file.file.close()
            return {
                "id": str(asset.id),
                "url": service.url(asset.id),
                "variant_id": (
                    str(existing_photo.variant_id)
                    if existing_photo and existing_photo.variant_id
                    else None
                ),
            }
    catalog.require_version(product, expected_version)
    service.seed_gallery(db, product)
    photos = service.trusted_gallery(db, product)
    if variant_id is not None:
        variant_photos = [
            p for p in photos if p.get("variant_id") == str(variant_id)
        ]
        if len(variant_photos) >= service.MAX_VARIANT_PHOTOS:
            raise HTTPException(
                409,
                "Each variant can have up to five photos. Remove one before uploading.",
            )
    else:
        shared_photos = [p for p in photos if not p.get("variant_id")]
        if len(shared_photos) >= service.MAX_PRODUCT_PHOTOS:
            raise HTTPException(
                409, "A product can have up to ten photos. Remove one before uploading."
            )
    if len(photos) >= service.MAX_TOTAL_GALLERY_PHOTOS:
        raise HTTPException(
            409, "Maximum product photo gallery capacity reached."
        )
    if not service.acquire_transform():
        raise HTTPException(429, "Image processor busy", headers={"Retry-After": "2"})
    asset_id = uuid4()
    commit_attempted = False
    try:
        variants = service.transform(raw)
        asset = MediaAsset(
            id=asset_id,
            store_id=product.store_id,
            product_id=product.id,
            upload_command_id=command_id,
            upload_fingerprint=fingerprint,
        )
        service.put(asset.id, variants)
        db.add(asset)
        db.flush()
        db.add(
            ProductPhoto(
                product_id=product.id,
                asset_id=asset.id,
                variant_id=variant_id,
                position=len(photos),
            )
        )
        if not photos:
            product.image_url = service.url(asset.id)
        product.version += 1
        commit_attempted = True
        db.commit()
        return {
            "id": str(asset.id),
            "url": service.url(asset.id),
            "variant_id": str(variant_id) if variant_id else None,
        }
    except Exception:
        db.rollback()
        # A failed commit acknowledgement may still represent a committed asset.
        # Preserve its files so a replay can recover the durable result. Files
        # without a public DB record remain inaccessible and can be reconciled.
        if not commit_attempted:
            try:
                service.discard(asset_id)
            except Exception:
                pass  # Orphan objects have no public DB authority.
        raise
    finally:
        service.processing.release()
        file.file.close()


class GalleryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    asset_ids: list[UUID] = Field(max_length=service.MAX_TOTAL_GALLERY_PHOTOS)
    cover_id: UUID | None = None
    variant_assignments: dict[UUID, UUID | None] | None = None


def remove_photo(db, product, asset):
    before = service.trusted_gallery(db, product)
    db.execute(
        delete(ProductPhoto).where(
            ProductPhoto.product_id == product.id, ProductPhoto.asset_id == asset.id
        )
    )
    asset.state = "revoked"
    db.flush()
    remaining = [photo for photo in before if photo["id"] != str(asset.id)]
    if product.image_url == service.url(asset.id):
        product.image_url = remaining[0]["url"] if remaining else None
    rows = list(
        db.scalars(
            select(ProductPhoto)
            .where(ProductPhoto.product_id == product.id)
            .order_by(ProductPhoto.position, ProductPhoto.asset_id)
        )
    )
    for position, row in enumerate(rows):
        row.position = position
    product.version += 1


@router.patch("/merchant/products/{ident}/gallery")
def update_gallery(
    ident: UUID,
    body: GalleryUpdate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    product = catalog.owned_product(db, user, ident)
    catalog.require_version(product, body.expected_version)
    service.seed_gallery(db, product)
    current = {UUID(photo["id"]) for photo in service.trusted_gallery(db, product)}
    if (
        len(body.asset_ids) != len(set(body.asset_ids))
        or set(body.asset_ids) != current
    ):
        raise HTTPException(
            409, "The photo selection changed. Refresh before arranging photos."
        )
    if (current and body.cover_id not in current) or (
        not current and body.cover_id is not None
    ):
        raise HTTPException(422, "Choose a cover from this product's photos.")
    order = (
        ([body.cover_id] + [i for i in body.asset_ids if i != body.cover_id])
        if current
        else []
    )
    rows = {
        row.asset_id: row
        for row in db.scalars(
            select(ProductPhoto).where(ProductPhoto.product_id == product.id)
        )
    }
    if body.variant_assignments:
        from api.modules.catalog.models import CatalogVariant

        requested_vids = {
            vid for vid in body.variant_assignments.values() if vid is not None
        }
        if requested_vids:
            owned_vids = set(
                db.scalars(
                    select(CatalogVariant.id).where(
                        CatalogVariant.product_id == product.id,
                        CatalogVariant.id.in_(requested_vids),
                    )
                )
            )
            if requested_vids - owned_vids:
                raise HTTPException(
                    422, "Choose a variant that belongs to this product."
                )
    for position, photo_asset_id in enumerate(order):
        rows[photo_asset_id].position = position
        if body.variant_assignments and photo_asset_id in body.variant_assignments:
            rows[photo_asset_id].variant_id = body.variant_assignments[photo_asset_id]
    if body.variant_assignments:
        per_variant: dict[UUID, int] = {}
        shared_count = 0
        for row in rows.values():
            if row.variant_id is None:
                shared_count += 1
            else:
                per_variant[row.variant_id] = per_variant.get(row.variant_id, 0) + 1
        if shared_count > service.MAX_PRODUCT_PHOTOS:
            raise HTTPException(
                409,
                "A product can have up to ten shared photos. Remove one before reassigning.",
            )
        if any(count > service.MAX_VARIANT_PHOTOS for count in per_variant.values()):
            raise HTTPException(
                409,
                "Each variant can have up to five photos. Remove one before reassigning.",
            )
    product.image_url = service.url(order[0]) if order else None
    product.version += 1
    db.commit()
    return {"images": service.trusted_gallery(db, product), "version": product.version}


@router.delete("/merchant/products/{ident}/photos/{asset_id}", status_code=204)
def delete_photo(
    ident: UUID,
    asset_id: UUID,
    expected_version: int = Query(ge=1),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    product = catalog.owned_product(db, user, ident)
    catalog.require_version(product, expected_version)
    service.seed_gallery(db, product)
    if str(asset_id) not in {
        photo["id"] for photo in service.trusted_gallery(db, product)
    }:
        raise HTTPException(404, "Product photo not found")
    remove_photo(db, product, db.get(MediaAsset, asset_id))
    db.commit()
    return Response(status_code=204)


@router.get("/merchant/products/{ident}/photos/{asset_id}/{width}.webp")
def merchant_photo(
    ident: UUID,
    asset_id: UUID,
    width: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    product = catalog.owned_product(db, user, ident)
    if str(asset_id) not in {
        photo["id"] for photo in service.trusted_gallery(db, product)
    }:
        raise HTTPException(404, "Product photo not found")
    try:
        raw = service.read(asset_id, width)
    except FileNotFoundError:
        raise HTTPException(404, "Product photo not found") from None
    return Response(
        raw,
        media_type="image/webp",
        headers={
            "Cache-Control": "no-store, private",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.delete("/merchant/{ident}", status_code=204)
def revoke(ident: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, ident)
    if not asset:
        raise HTTPException(404, "Image not found")
    if asset.product_id is None:
        from api.v1.app.store.managers.store_manager import StoreManager

        store = StoreManager(user).owned(db, asset.store_id)
        asset.state = "revoked"
        if service.logo_asset_id(store.logo_url) == asset.id:
            store.logo_url = None
        db.commit()
        return Response(status_code=204)
    product = catalog.owned_product(db, user, asset.product_id)
    service.seed_gallery(db, product)
    remove_photo(db, product, asset)
    db.commit()
    return Response(status_code=204)


@router.get("/public/{ident}/{width}.webp")
def public(ident: UUID, width: int, db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, ident)
    if not asset or asset.state != "public":
        raise HTTPException(404, "Image not found")
    if asset.product_id is None:
        from api.v1.app.store.models.store_model import Store
        from api.v1.app.enums.enums import StoreStatus

        store = db.get(Store, asset.store_id)
        if (
            not store
            or store.deleted_at
            or store.store_status != StoreStatus.ACTIVE
            or service.trusted_logo(db, store) != service.url(asset.id)
        ):
            raise HTTPException(404, "Image not found")
    else:
        product = catalog.public_product(db, asset.product_id)
        if str(ident) not in {
            photo["id"] for photo in service.trusted_gallery(db, product)
        }:
            raise HTTPException(404, "Image not found")
    try:
        raw = service.read(ident, width)
    except FileNotFoundError:
        raise HTTPException(404, "Image not found") from None
    return Response(
        raw,
        media_type="image/webp",
        headers={
            "Cache-Control": f"public, max-age={settings.MEDIA_CACHE_SECONDS}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )
