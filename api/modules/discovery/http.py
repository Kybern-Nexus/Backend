"""Private discovery preferences; explicit guest request choices remain stateless."""

from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request, Response, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user, PRIVATE
from api.infrastructure.identity.limiting import EndpointRateLimit
from api.infrastructure.identity.transport import account_credentials
from api.v1.utils.config import settings
from . import schemas, service

router = APIRouter(prefix="/api/v1/discovery", tags=["Discovery preferences"])
discovery_limit = EndpointRateLimit(per_ip=180, per_actor=120, scope="discovery")


async def optional_user(request: Request, db: Session = Depends(get_db)):
    if account_credentials(request, settings):
        return await current_user(request, db)
    return None


@router.get("/options")
def options(response: Response, db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return service.options(db)


@router.get("/preferences")
def preferences(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return service.preferences(db, user.id)


@router.put("/preferences")
def update_preferences(
    body: schemas.UpdatePreferences,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.update_preferences(db, user.id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/preferences/reset")
def reset_preferences(
    body: schemas.Reset,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.reset_preferences(db, user.id, body.expected_revision)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/signals")
def record_signal(
    body: schemas.Signal,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.record_signal(db, user.id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/merchant-location")
def merchant_location(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return service.merchant_location(db, user)


@router.put("/merchant-location")
def update_merchant_location(
    body: schemas.MerchantLocation,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.update_merchant_location(db, user, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/products", dependencies=[Depends(discovery_limit)])
def products(
    response: Response,
    mode: Literal["latest", "for_you"] = "latest",
    q: str = Query("", max_length=100),
    category: str | None = Query(None, max_length=100),
    store_id: UUID | None = None,
    location: str | None = Query(None, max_length=250),
    state: str | None = Query(None, max_length=20),
    latitude: float | None = Query(None, ge=-90, le=90, allow_inf_nan=False),
    longitude: float | None = Query(None, ge=-180, le=180, allow_inf_nan=False),
    radius_km: float | None = Query(None, ge=1, le=500, allow_inf_nan=False),
    interests: list[str] | None = Query(None, max_length=12),
    personalization_enabled: bool | None = None,
    page: int = Query(1, ge=1, le=100),
    size: int = Query(20, ge=1, le=50),
    user=Depends(optional_user),
    db: Session = Depends(get_db),
):
    try:
        if radius_km is not None and latitude is None:
            raise ValueError("A radius requires explicit coordinates")
        scope = (
            schemas.Scope(
                location=location or None,
                state=state or None,
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km or 50,
            )
            if any(v is not None for v in (location, state, latitude, longitude))
            else None
        )
        if interests is not None:
            interests = schemas.Preferences(interests=interests).interests
    except (ValidationError, ValueError):
        raise HTTPException(
            422,
            "Choose valid interests and one explicit location scope.",
            headers=PRIVATE,
        ) from None
    response.headers.update(PRIVATE)
    return service.feed(
        db,
        user_id=user.id if user else None,
        mode=mode,
        q=q,
        category=category,
        store_id=store_id,
        page=page,
        size=size,
        explicit_scope=scope,
        interests=interests,
        personalization_enabled=personalization_enabled,
    )
