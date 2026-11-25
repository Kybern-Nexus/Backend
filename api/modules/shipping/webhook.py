"""Shipbubble callback: authenticate and commit before acknowledging."""

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings

from . import tracking

router = APIRouter(prefix="/api/v1/integrations/shipbubble", include_in_schema=False)
HEADERS = {"Cache-Control": "no-store, private"}
logger = logging.getLogger("martsplaza.diagnostics")


def rejected(reason):
    # Only fixed codes reach the diagnostic formatter; never log headers or bodies.
    if reason not in {
        "signature_missing",
        "signature_multiple",
        "signature_format",
        "signature_mismatch",
        "body_invalid",
        "payload_invalid",
    }:
        reason = "payload_invalid"
    logger.warning("", extra={"event": f"shipping.webhook.{reason}"})


@router.post("/webhook")
async def webhook(request: Request):
    try:
        tracking.configure(settings)
        if not settings.SHIPPING_WEBHOOK_ENABLED:
            raise ValueError()
    except ValueError:
        raise HTTPException(404, "Not available", headers=HEADERS) from None
    signatures = request.headers.getlist("x-ship-signature")
    if len(signatures) != 1:
        rejected("signature_missing" if not signatures else "signature_multiple")
        raise HTTPException(401, "Invalid notification", headers=HEADERS)
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415, "Use JSON", headers=HEADERS)
    raw = bytearray()
    try:
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 65536:
                raise HTTPException(413, "Request too large", headers=HEADERS)
            raw.extend(chunk)
        result = await run_in_threadpool(
            tracking.record, SessionLocal, bytes(raw), signatures[0], settings
        )
    except ClientDisconnect:
        raise HTTPException(400, "Incomplete notification", headers=HEADERS) from None
    except tracking.InvalidNotification as exc:
        rejected(exc.reason)
        raise HTTPException(401, "Invalid notification", headers=HEADERS) from None
    except (ValueError, SQLAlchemyError):
        raise HTTPException(
            503, "Notification intake unavailable", headers=HEADERS
        ) from None
    return JSONResponse(result, headers=HEADERS)
