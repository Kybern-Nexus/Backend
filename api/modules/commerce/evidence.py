"""Participant-only photo evidence; no public media path or financial authority."""

import base64
import hashlib
import warnings
from io import BytesIO
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field
from sqlalchemy import select, func
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.conversations.crypto import seal, open_text
from api.v1.utils.config import settings
from . import disputes
from .dispute_models import DisputeCase, DisputeEntry
from .evidence_models import DisputeEvidence
from .service import reject


class Upload(disputes.Command):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def limits():
    return {
        "max_upload_bytes": settings.DISPUTE_PHOTO_MAX_BYTES,
        "photos_per_case": settings.DISPUTE_PHOTOS_PER_CASE,
        "photos_per_order": settings.DISPUTE_PHOTOS_PER_ORDER,
        "accepted_types": ["image/jpeg", "image/png", "image/webp"],
    }


def normalize(raw):
    if not raw or len(raw) > settings.DISPUTE_PHOTO_MAX_BYTES:
        reject("Choose a photo within the upload size limit", 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if (
                    source.format not in ("JPEG", "PNG", "WEBP")
                    or getattr(source, "n_frames", 1) != 1
                ):
                    raise ValueError()
                if source.width * source.height > settings.DISPUTE_PHOTO_MAX_PIXELS:
                    raise ValueError()
                source.load()
                oriented = ImageOps.exif_transpose(source).convert("RGB")
                clean = Image.new("RGB", oriented.size)
                clean.paste(oriented)
                clean.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                output = BytesIO()
                clean.save(output, format="WEBP", quality=82)
                value = output.getvalue()
                if len(value) > 524288:
                    reject("Choose a smaller or simpler photo", 413)
                return value, clean.width, clean.height
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        reject("Use a nonanimated JPEG, PNG or WebP photo within the image limits", 422)


def binding(case, row):
    return f"v1:dispute-evidence:{case.store_id}:{case.buyer_id}:{case.order_id}:{case.id}:{row.id}:{row.entry_id}:{row.actor_id}"


def metadata(row):
    return {
        "id": str(row.id),
        "media_type": "image/webp",
        "byte_length": row.byte_length,
        "width": row.width,
        "height": row.height,
        "occurred_at": row.occurred_at,
    }


@observed("dispute.evidence.upload")
def upload(db, user, order_id, case_id, client_id, raw, *, now=None):
    # Authorize before decoding. Decode outside the order lock, then reauthorize
    # under that lock so uploads and case decisions cannot race.
    disputes.access(db, user, order_id, case_id)
    content, width, height = normalize(raw)
    command = Upload(client_id=client_id, source_sha256=hashlib.sha256(raw).hexdigest())
    _, case = disputes.access(db, user, order_id, case_id, lock=True)
    old = db.scalar(
        select(DisputeEntry).where(
            DisputeEntry.case_id == case.id, DisputeEntry.client_id == client_id
        )
    )
    if old:
        if old.fingerprint != disputes.ledger.digest(
            {
                "kind": "statement",
                "actor_id": str(user.id),
                **command.model_dump(mode="json"),
            }
        ):
            reject("This dispute command changed")
        row = db.scalar(
            select(DisputeEvidence).where(DisputeEvidence.entry_id == old.id)
        )
        if not row:
            reject("This command belongs to another case action")
        return metadata(row)
    count = db.scalar(
        select(func.count())
        .select_from(DisputeEvidence)
        .where(DisputeEvidence.case_id == case.id)
    )
    total = db.scalar(
        select(func.count())
        .select_from(DisputeEvidence)
        .join(DisputeCase, DisputeCase.id == DisputeEvidence.case_id)
        .where(DisputeCase.order_id == order_id)
    )
    if (
        count >= settings.DISPUTE_PHOTOS_PER_CASE
        or total >= settings.DISPUTE_PHOTOS_PER_ORDER
    ):
        reject("This case or order has reached its evidence photo limit", 409)
    now = now or utcnow()
    entry = disputes.append(
        db,
        case,
        user.id,
        "statement",
        command,
        text="Evidence photo attached.",
        now=now,
    )
    row = DisputeEvidence(
        id=uuid4(),
        case_id=case.id,
        entry_id=entry.id,
        actor_id=user.id,
        source_sha256=command.source_sha256,
        content_sha256=hashlib.sha256(content).hexdigest(),
        byte_length=len(content),
        width=width,
        height=height,
        occurred_at=now,
    )
    row.ciphertext = seal(base64.b64encode(content).decode(), binding(case, row))
    db.add(row)
    db.flush()
    return metadata(row)


@observed("dispute.evidence.read")
def read(db, user, order_id, case_id, evidence_id):
    _, case = disputes.access(db, user, order_id, case_id)
    return read_payload(db, case, evidence_id)


def read_payload(db, case, evidence_id):
    row = db.scalar(
        select(DisputeEvidence).where(
            DisputeEvidence.id == evidence_id, DisputeEvidence.case_id == case.id
        )
    )
    if not row:
        reject("Evidence photo unavailable", 404)
    try:
        raw = base64.b64decode(
            open_text(row.ciphertext, binding(case, row)), validate=True
        )
        if (
            len(raw) != row.byte_length
            or hashlib.sha256(raw).hexdigest() != row.content_sha256
        ):
            raise ValueError()
    except ValueError:
        reject("Evidence photo temporarily unavailable", 503)
    return raw
