"""Explicitly enabled staging callback; acknowledgement means durable intake only."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from api.infrastructure.payluk_persistence import record_notification, staging_config
from api.infrastructure.payluk_webhooks import InvalidPaylukWebhook
from api.v1.database import db as database
from api.v1.utils.config import settings

router = APIRouter(prefix="/api/v1/integrations/payluk/staging", include_in_schema=False)
HEADERS = {"Cache-Control": "no-store, private"}


@router.post("/webhook")
async def webhook(request: Request):
    try:
        flag = (
            "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED"
            if settings.PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED
            else "PAYLUK_STAGING_WEBHOOK_ENABLED"
        )
        staging_config(settings, flag)
    except ValueError:
        raise HTTPException(404, "Not available", headers=HEADERS) from None
    signatures = request.headers.getlist("x-payluk-signature")
    if len(signatures) != 1:
        raise HTTPException(401, "Invalid notification", headers=HEADERS)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Use JSON", headers=HEADERS)
    raw = bytearray()
    try:
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 65536:
                raise HTTPException(413, "Request too large", headers=HEADERS)
            raw.extend(chunk)
        result = await run_in_threadpool(
            record_notification, database.SessionLocal,
            raw_body=bytes(raw), signature=signatures[0], config=settings,
        )
    except ClientDisconnect:
        raise HTTPException(400, "Incomplete notification", headers=HEADERS) from None
    except InvalidPaylukWebhook:
        raise HTTPException(401, "Invalid notification", headers=HEADERS) from None
    except (ValueError, SQLAlchemyError):
        raise HTTPException(503, "Notification intake unavailable", headers=HEADERS) from None
    return JSONResponse(result, status_code=202, headers=HEADERS)
