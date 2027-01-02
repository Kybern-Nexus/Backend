"""Zero-login, token-scoped rider endpoints for manual local partners (e.g. Simbi Logistics).

Authority is the unguessable single-booking token only. These endpoints never release escrow,
never create a release review and never expose prices, payment or account data.
"""

from __future__ import annotations

import hashlib
import hmac
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from api.infrastructure.identity.limiting import EndpointRateLimit
from api.v1.database.db import get_db
from api.v1.utils.config import settings

from . import local_partners

router = APIRouter(
    prefix="/api/v1/shipping/rider", tags=["Local dispatch rider link"]
)
PRIVATE = {"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex, nofollow"}
_rate = EndpointRateLimit(per_ip=60, per_actor=30, scope="rider-link")
_PHONE_RE = re.compile(r"^[0-9+()\-\s]{7,32}$")


class RiderPickup(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rider_name: str | None = Field(default=None, max_length=120)
    rider_phone: str | None = Field(default=None, max_length=32)


class RiderDeliver(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    handover_code: str | None = Field(default=None, max_length=6)
    note: str | None = Field(default=None, max_length=500)


def _opaque(value: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        value.encode(),
        hashlib.sha256,
    ).hexdigest()


@router.get("/{token}", dependencies=[Depends(_rate)])
def rider_brief(token: str, response: Response, db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    link = local_partners.resolve_token(db, token)
    return local_partners.rider_view(db, link)


@router.post("/{token}/pickup", dependencies=[Depends(_rate)])
def rider_pickup(
    token: str,
    body: RiderPickup,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    if body.rider_phone and not _PHONE_RE.fullmatch(body.rider_phone):
        raise HTTPException(422, "Enter a valid rider phone number.")
    link = local_partners.resolve_token(db, token)
    result = local_partners.record_pickup(
        db,
        link,
        settings,
        rider_name=body.rider_name,
        rider_phone=body.rider_phone,
    )
    db.commit()
    return result


@router.post("/{token}/deliver", dependencies=[Depends(_rate)])
def rider_deliver(
    token: str,
    body: RiderDeliver,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    link = local_partners.resolve_token(db, token)
    result = local_partners.record_delivery(
        db,
        link,
        settings,
        handover_code=body.handover_code,
        note=body.note,
        source="rider_link",
    )
    db.commit()
    return result
