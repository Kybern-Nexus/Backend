"""Bounded raster decoding and immutable, server-generated object paths."""

from io import BytesIO
from pathlib import Path
import os
import warnings
import re
from urllib.parse import urlsplit
from uuid import UUID
from threading import BoundedSemaphore
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import HTTPException
from sqlalchemy import select
from api.v1.utils.config import settings
from .models import MediaAsset, ProductPhoto

WIDTHS = (320, 768, 1600)
MAX_PRODUCT_PHOTOS = 10
MAX_VARIANT_PHOTOS = 5
MAX_TOTAL_GALLERY_PHOTOS = 100
# Catalog photos, store logos and review photos share one process memory budget.
processing = BoundedSemaphore(settings.MEDIA_TRANSFORM_CONCURRENCY)


def acquire_transform():
    return processing.acquire(timeout=settings.MEDIA_TRANSFORM_WAIT_SECONDS)


def transform(raw):
    if len(raw) > settings.MEDIA_MAX_BYTES:
        raise HTTPException(413, "Image is too large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
                if (
                    source.format not in ("JPEG", "PNG", "WEBP")
                    or getattr(source, "n_frames", 1) != 1
                ):
                    raise ValueError("Unsupported image")
                if source.width * source.height > settings.MEDIA_MAX_PIXELS:
                    raise ValueError("Too many pixels")
                source.load()
                oriented = ImageOps.exif_transpose(source).convert("RGB")
                clean = Image.new("RGB", oriented.size)
                clean.paste(oriented)
                result = {}
                for width in WIDTHS:
                    image = clean.copy()
                    image.thumbnail((width, width), Image.Resampling.LANCZOS)
                    output = BytesIO()
                    image.save(output, format="WEBP", quality=82)
                    result[width] = output.getvalue()
                return result
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(
            422, "Use a nonanimated JPEG, PNG or WebP within the image limits"
        ) from None


def key(ident, width, *, namespace="catalog"):
    # Both arguments originate from typed UUID / finite server widths.
    if width not in WIDTHS or namespace not in {"catalog", "reviews"}:
        raise HTTPException(404, "Image not found")
    return f"{'private' if namespace == 'reviews' else 'public'}/{namespace}/{ident}/{width}.webp"


def local_path(ident, width, *, namespace="catalog"):
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / key(ident, width, namespace=namespace)).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(404, "Image not found")
    return path


def s3():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.MEDIA_S3_ENDPOINT or None,
        aws_access_key_id=settings.MEDIA_S3_ACCESS_KEY.get_secret_value() or None,
        aws_secret_access_key=settings.MEDIA_S3_SECRET_KEY.get_secret_value() or None,
        region_name=getattr(settings, "MEDIA_S3_REGION", "auto") or "auto",
        verify=settings.SERVICE_CA_FILE or True,
        config=Config(
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=10,
            retries={"max_attempts": 3},
        ),
    )


def bucket(namespace):
    if namespace == "catalog":
        if not settings.MEDIA_PUBLIC_BUCKET:
            raise HTTPException(503, "Public media bucket is not configured")
        return settings.MEDIA_PUBLIC_BUCKET
    if (
        namespace == "reviews"
        and settings.MEDIA_REVIEW_PRIVATE_BUCKET
        and settings.MEDIA_REVIEW_PRIVATE_BUCKET != settings.MEDIA_PUBLIC_BUCKET
    ):
        return settings.MEDIA_REVIEW_PRIVATE_BUCKET
    raise HTTPException(
        503, "A separate private review-media bucket must be configured"
    )


def put(ident, variants, *, namespace="catalog"):
    if settings.MEDIA_DRIVER == "s3":
        client = s3()
        for width, raw in variants.items():
            client.put_object(
                Bucket=bucket(namespace),
                Key=key(ident, width, namespace=namespace),
                Body=raw,
                ContentType="image/webp",
            )
    else:
        for width, raw in variants.items():
            path = local_path(ident, width, namespace=namespace)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(raw)
            os.replace(temporary, path)


def read(ident, width, *, namespace="catalog"):
    if settings.MEDIA_DRIVER == "s3":
        from botocore.exceptions import ClientError

        try:
            body = s3().get_object(
                Bucket=bucket(namespace),
                Key=key(ident, width, namespace=namespace),
            )["Body"]
            try:
                raw = body.read(settings.MEDIA_MAX_BYTES + 1)
            finally:
                body.close()
            if len(raw) > settings.MEDIA_MAX_BYTES:
                raise HTTPException(413, "Stored image exceeds the media limit")
            return raw
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in (
                "NoSuchKey",
                "404",
                "NotFound",
            ):
                raise FileNotFoundError("Image not found") from None
            raise
    return local_path(ident, width, namespace=namespace).read_bytes()


def url(ident):
    origin = settings.MEDIA_PUBLIC_ORIGIN or settings.FRONTEND_URL
    return origin.rstrip("/") + public_path(ident)


def public_path(ident):
    """Persist managed references without binding them to a deployment hostname."""
    return f"/api/v1/media/public/{ident}/768.webp"


def cover_asset(db, product):
    if not product.image_url:
        return None
    match = re.search(
        r"/api/v1/media/public/([0-9a-f-]{36})/768\.webp$", product.image_url
    )
    try:
        ident = UUID(match.group(1)) if match else None
    except ValueError:
        return None
    asset = db.get(MediaAsset, ident) if ident else None
    return (
        asset
        if (
            asset
            and asset.product_id == product.id
            and asset.store_id == product.store_id
            and asset.state == "public"
            and product.image_url == url(asset.id)
        )
        else None
    )


def trusted_gallery(db, product):
    rows = list(
        db.execute(
            select(MediaAsset, ProductPhoto.variant_id)
            .join(ProductPhoto, ProductPhoto.asset_id == MediaAsset.id)
            .where(
                ProductPhoto.product_id == product.id,
                MediaAsset.product_id == product.id,
                MediaAsset.store_id == product.store_id,
                MediaAsset.state == "public",
            )
            .order_by(ProductPhoto.position, ProductPhoto.asset_id)
            .limit(MAX_TOTAL_GALLERY_PHOTOS)
        ).all()
    )
    cover = cover_asset(db, product)
    if not rows and cover:
        rows = [(cover, None)]
    elif (
        cover
        and not getattr(product, "default_variant_id", None)
        and any(a.id == cover.id for a, _ in rows)
    ):
        rows.sort(key=lambda pair: pair[0].id != cover.id)
    return [
        {
            "id": str(a.id),
            "url": url(a.id),
            "variant_id": str(vid) if vid else None,
        }
        for a, vid in rows
    ]


def trusted_image(db, product):
    photos = trusted_gallery(db, product)
    return photos[0]["url"] if photos else None


def seed_gallery(db, product):
    """Preserve exactly the existing trusted cover, never historical uploads."""
    if (
        db.scalar(
            select(ProductPhoto.asset_id)
            .where(ProductPhoto.product_id == product.id)
            .limit(1)
        )
        is None
    ):
        cover = cover_asset(db, product)
        if cover:
            db.add(ProductPhoto(product_id=product.id, asset_id=cover.id, position=0))
            db.flush()


def discard(ident, *, namespace="catalog"):
    """Best-effort rollback cleanup; unreferenced objects are never public."""
    if settings.MEDIA_DRIVER == "s3":
        s3().delete_objects(
            Bucket=bucket(namespace),
            Delete={
                "Objects": [
                    {"Key": key(ident, width, namespace=namespace)} for width in WIDTHS
                ]
            },
        )
    else:
        for width in WIDTHS:
            local_path(ident, width, namespace=namespace).unlink(missing_ok=True)


def logo_asset_id(logo_url):
    """Accept a stable managed path or an explicitly configured public origin."""
    if not logo_url:
        return None
    try:
        parts = urlsplit(logo_url)
        origins = {
            (configured.scheme.lower(), configured.netloc.lower())
            for value in (settings.MEDIA_PUBLIC_ORIGIN, settings.FRONTEND_URL)
            if value
            for configured in [urlsplit(value)]
        }
    except (TypeError, ValueError):
        return None
    if (
        parts.query
        or parts.fragment
        or parts.username
        or parts.password
        or (
            (parts.scheme or parts.netloc)
            and (
                parts.scheme.lower() not in {"http", "https"}
                or (parts.scheme.lower(), parts.netloc.lower()) not in origins
            )
        )
        or (not parts.scheme and not parts.netloc and logo_url != parts.path)
    ):
        return None
    match = re.fullmatch(r"/api/v1/media/public/([0-9a-f-]{36})/768\.webp", parts.path)
    if not match:
        return None
    try:
        return UUID(match.group(1))
    except ValueError:
        return None


def trusted_logo(db, store):
    """A store logo is an exact owned, active managed-media reference."""
    if not store or not store.logo_url:
        return None
    ident = logo_asset_id(store.logo_url)
    asset = db.get(MediaAsset, ident) if ident else None
    if (
        asset
        and asset.product_id is None
        and asset.store_id == store.id
        and asset.state == "public"
    ):
        return url(asset.id)
    return None
