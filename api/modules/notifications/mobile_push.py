"""Native mobile Expo Push device registration and best-effort delivery."""

import logging
import re
from uuid import UUID, uuid4

import requests
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, DateTime, ForeignKey, Index, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, current_user
from api.infrastructure.identity.sessions import utcnow
from api.v1.database.db import Base, get_db

logger = logging.getLogger("martsplaza.notifications.mobile_push")

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_EXPO_TOKEN_RE = re.compile(r"^(?:ExponentPushToken|ExpoPushToken)\[[A-Za-z0-9_-]{8,128}\]$")


class MobilePushDevice(Base):
    __tablename__ = "mobile_push_devices"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    device_id = Column(String(128), nullable=False)
    platform = Column(String(16), nullable=False)
    expo_push_token = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "device_id", name="uq_mobile_push_user_device"),
        Index("ix_mobile_push_devices_user_active", "user_id", "revoked_at"),
    )


class RegisterDeviceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device_id: str = Field(min_length=1, max_length=128)
    platform: str = Field(pattern=r"^(ios|android)$")
    expo_push_token: str = Field(min_length=16, max_length=255)


class UnregisterDeviceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device_id: str = Field(min_length=1, max_length=128)


router = APIRouter(
    prefix="/api/v1/mobile/notifications", tags=["Mobile push notifications"]
)


@router.post("/device", status_code=200)
def register_device(
    body: RegisterDeviceBody,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if not _EXPO_TOKEN_RE.match(body.expo_push_token):
        raise HTTPException(422, "Invalid Expo push token format.", headers=PRIVATE)
    now = utcnow()
    existing = db.scalar(
        select(MobilePushDevice).where(
            MobilePushDevice.user_id == user.id,
            MobilePushDevice.device_id == body.device_id,
        )
    )
    if existing:
        existing.expo_push_token = body.expo_push_token
        existing.platform = body.platform
        existing.revoked_at = None
        existing.updated_at = now
    else:
        db.add(
            MobilePushDevice(
                id=uuid4(),
                user_id=user.id,
                device_id=body.device_id,
                platform=body.platform,
                expo_push_token=body.expo_push_token,
                created_at=now,
                updated_at=now,
            )
        )
    db.commit()
    response.headers.update(PRIVATE)
    return {"registered": True, "device_id": body.device_id}


@router.delete("/device", status_code=200)
def unregister_device(
    body: UnregisterDeviceBody,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    now = utcnow()
    existing = db.scalar(
        select(MobilePushDevice).where(
            MobilePushDevice.user_id == user.id,
            MobilePushDevice.device_id == body.device_id,
        )
    )
    if existing and existing.revoked_at is None:
        existing.revoked_at = now
        existing.updated_at = now
        db.commit()
    response.headers.update(PRIVATE)
    return {"unregistered": True}


def send_expo_push(
    db: Session,
    user_id: UUID,
    *,
    title: str,
    body: str,
    data: dict | None = None,
) -> None:
    """Best-effort Expo push delivery to all active mobile devices for a user."""
    try:
        devices = list(
            db.scalars(
                select(MobilePushDevice).where(
                    MobilePushDevice.user_id == user_id,
                    MobilePushDevice.revoked_at.is_(None),
                )
            )
        )
        if not devices:
            return
        messages = [
            {
                "to": dev.expo_push_token,
                "sound": "default",
                "title": title[:120],
                "body": body[:240],
                "data": data or {},
            }
            for dev in devices
        ]
        res = requests.post(
            EXPO_PUSH_URL,
            json=messages,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=4,
        )
        if res.ok:
            tickets = res.json().get("data")
            if isinstance(tickets, list):
                now = utcnow()
                changed = False
                for dev, ticket in zip(devices, tickets):
                    if (
                        isinstance(ticket, dict)
                        and ticket.get("status") == "error"
                        and (ticket.get("details") or {}).get("error")
                        == "DeviceNotRegistered"
                    ):
                        dev.revoked_at = now
                        dev.updated_at = now
                        changed = True
                if changed:
                    db.commit()
    except Exception:
        logger.debug("expo push delivery skipped for user %s", user_id)
