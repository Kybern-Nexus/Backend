from threading import BoundedSemaphore
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Response
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user
from api.v1.database.db import get_db
from api.modules.catalog import service as catalog
from api.v1.utils.config import settings
from api.modules.catalog.observability import observed
from .models import MediaAsset
from . import service

router = APIRouter(prefix="/api/v1/media", tags=["Public catalog images"])
processing = BoundedSemaphore(1)


@router.post("/merchant/products/{ident}", status_code=201)
@observed("media.transform")
def upload(
    ident: UUID,
    file: UploadFile = File(...),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    # Authorize before decoding or writing. Never accept client keys/buckets/purposes.
    product = catalog.owned_product(db, user, ident)
    if not processing.acquire(blocking=False):
        raise HTTPException(429, "Image processor busy", headers={"Retry-After": "2"})
    try:
        raw = file.file.read(settings.MEDIA_MAX_BYTES + 1)
        variants = service.transform(raw)
        asset = MediaAsset(id=uuid4(), store_id=product.store_id, product_id=product.id)
        service.put(asset.id, variants)
        db.add(asset)
        product.image_url = service.url(asset.id)
        product.version += 1
        db.commit()
        return {"id": str(asset.id), "url": product.image_url}
    finally:
        processing.release()
        file.file.close()


@router.delete("/merchant/{ident}", status_code=204)
def revoke(ident: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, ident)
    if not asset:
        raise HTTPException(404, "Image not found")
    product = catalog.owned_product(db, user, asset.product_id)
    asset.state = "revoked"
    if product.image_url == service.url(asset.id):
        product.image_url = None
        product.version += 1
    db.commit()
    return Response(status_code=204)


@router.get("/public/{ident}/{width}.webp")
def public(ident: UUID, width: int, db: Session = Depends(get_db)):
    asset = db.get(MediaAsset, ident)
    if not asset or asset.state != "public":
        raise HTTPException(404, "Image not found")
    product = catalog.public_product(db, asset.product_id)
    if service.trusted_image(db, product) != service.url(ident):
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
