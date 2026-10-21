"""Bounded raster decoding and immutable, server-generated object paths."""

from io import BytesIO
from pathlib import Path
import os
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import HTTPException
from sqlalchemy import select
from api.v1.utils.config import settings
from .models import MediaAsset

WIDTHS = (320, 768, 1600)


def transform(raw):
    if len(raw) > settings.MEDIA_MAX_BYTES:
        raise HTTPException(413, "Image is too large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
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


def key(ident, width):
    # Both arguments originate from typed UUID / finite server widths.
    if width not in WIDTHS:
        raise HTTPException(404, "Image not found")
    return f"public/catalog/{ident}/{width}.webp"


def local_path(ident, width):
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / key(ident, width)).resolve()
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
        verify=settings.SERVICE_CA_FILE or True,
        config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 2}),
    )


def put(ident, variants):
    if settings.MEDIA_DRIVER == "s3":
        client = s3()
        for width, raw in variants.items():
            client.put_object(
                Bucket=settings.MEDIA_PUBLIC_BUCKET,
                Key=key(ident, width),
                Body=raw,
                ContentType="image/webp",
            )
    else:
        for width, raw in variants.items():
            path = local_path(ident, width)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(raw)
            os.replace(temporary, path)


def read(ident, width):
    if settings.MEDIA_DRIVER == "s3":
        return (
            s3()
            .get_object(Bucket=settings.MEDIA_PUBLIC_BUCKET, Key=key(ident, width))[
                "Body"
            ]
            .read(settings.MEDIA_MAX_BYTES + 1)
        )
    return local_path(ident, width).read_bytes()


def url(ident):
    origin = settings.MEDIA_PUBLIC_ORIGIN or settings.FRONTEND_URL
    return origin.rstrip("/") + f"/api/v1/media/public/{ident}/768.webp"


def trusted_image(db, product):
    if not product.image_url:
        return None
    asset = db.scalar(
        select(MediaAsset)
        .where(
            MediaAsset.product_id == product.id,
            MediaAsset.store_id == product.store_id,
            MediaAsset.state == "public",
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(1)
    )
    return url(asset.id) if asset and product.image_url == url(asset.id) else None
