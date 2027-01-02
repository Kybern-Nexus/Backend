"""Admin controls for manual local dispatch partners (Simbi Logistics)."""

from __future__ import annotations

from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from api.infrastructure.jobs.models import utcnow
from api.modules.admin.auth import (
    PRIVATE,
    check_admin_csrf as check_csrf,
    current_admin as current_user,
)
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.shipping import local_partners
from api.modules.shipping.local_dispatch_models import (
    ShippingLocalPartner,
    ShippingRiderLink,
)
from api.modules.shipping.models import ShippingBooking
from api.modules.support import access
from api.v1.database.db import get_db
from api.v1.utils.config import settings

from .http import _require_admin

router = APIRouter(prefix="/api/v1/admin/shipping", tags=["Admin"])
MAX_RATE_MINOR = 100_000_000  # ₦1,000,000 safety ceiling per parcel


class ZoneBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    match_keywords: list[str] = Field(min_length=1, max_length=30)
    rate_minor: int = Field(gt=0, le=MAX_RATE_MINOR, strict=True)
    eta: str = Field(min_length=1, max_length=120)


class UpdatePartnerBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    enabled: bool
    routing_mode: str = Field(pattern="^(primary|fallback)$")
    whatsapp_phone: str | None = Field(default=None, max_length=32)
    support_phone: str | None = Field(default=None, max_length=32)
    pricing_mode: str = Field(pattern="^(flat|zone)$")
    flat_rate_minor: int | None = Field(default=None, gt=0, le=MAX_RATE_MINOR)
    zones: list[ZoneBody] = Field(default_factory=list, max_length=25)
    default_eta: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class BookingActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


def _masked(phone: str | None) -> str | None:
    if not phone:
        return None
    return "•" * max(len(phone) - 4, 0) + phone[-4:]


def _partner_out(row: ShippingLocalPartner) -> dict:
    data = local_partners.partner_to_dict(row)
    data["whatsapp_phone_masked"] = _masked(row.whatsapp_phone)
    return data


@router.get("/local-partners")
def list_local_partners(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "shipping.operate", "orders.read")
    response.headers.update(PRIVATE)
    return {"items": [_partner_out(r) for r in local_partners.list_partners(db)]}


@router.put("/local-partners/{partner_code}")
def update_local_partner(
    partner_code: str,
    body: UpdatePartnerBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "shipping.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    row = db.get(ShippingLocalPartner, partner_code, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Local dispatch partner not found")

    whatsapp = local_partners.validate_e164(body.whatsapp_phone, "WhatsApp number")
    support = local_partners.validate_e164(body.support_phone, "support phone")
    if body.pricing_mode == "flat" and body.flat_rate_minor is None:
        raise HTTPException(422, "Enter a flat rate in naira.")
    if body.pricing_mode == "zone" and not body.zones:
        raise HTTPException(422, "Add at least one zone rate.")
    if body.enabled and not whatsapp and body.routing_mode == "primary":
        # Primary routing without a WhatsApp target would strand merchants with no handoff.
        raise HTTPException(
            422, "Add the partner's WhatsApp number before enabling primary routing."
        )

    before = local_partners.partner_to_dict(row)
    now = utcnow()
    row.enabled = body.enabled
    row.routing_mode = body.routing_mode
    row.whatsapp_phone = whatsapp
    row.support_phone = support
    row.pricing_mode = body.pricing_mode
    row.flat_rate_minor = body.flat_rate_minor if body.pricing_mode == "flat" else row.flat_rate_minor
    row.zones = [z.model_dump() for z in body.zones]
    row.default_eta = body.default_eta
    row.updated_at = now
    row.updated_by_admin_id = user.id
    db.flush()
    access.audit(
        db,
        grant,
        "local_dispatch_partner_updated",
        f"staff:{user.id}",
        {
            "partner_code": partner_code,
            "reason": body.reason,
            "client_id": str(body.client_id),
            "before": {k: before[k] for k in before if k != "whatsapp_phone"},
            "after": {
                k: v
                for k, v in local_partners.partner_to_dict(row).items()
                if k != "whatsapp_phone"
            },
            "whatsapp_changed": before["whatsapp_phone"] != row.whatsapp_phone,
        },
        now=now,
    )
    db.commit()
    local_partners.invalidate_cache(partner_code)
    response.headers.update(PRIVATE)
    return _partner_out(row)


def _local_booking(db: Session, booking_id: UUID) -> tuple[ShippingBooking, CheckoutOrder]:
    booking = db.get(ShippingBooking, booking_id, with_for_update=True)
    if (
        booking is None
        or not booking.order_id
        or not local_partners.is_local_dispatch_booking(booking)
    ):
        raise HTTPException(404, "Local dispatch booking not found")
    order = db.get(CheckoutOrder, booking.order_id, with_for_update=True)
    if order is None or order.status != "paid":
        raise HTTPException(409, "This order is not available for local dispatch actions")
    return booking, order


@router.post("/bookings/{booking_id}/rider-link")
def reissue_rider_link(
    booking_id: UUID,
    body: BookingActionBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "shipping.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    booking, order = _local_booking(db, booking_id)
    existing = local_partners.active_rider_link(db, booking.id)
    link_id = uuid5(booking.id, f"admin-reissue:{body.client_id}")
    if existing is not None and existing.id == link_id:
        link, raw, url = local_partners.mint_rider_link(
            db, booking, order, existing.partner_code, settings
        )
    else:
        link, raw, url = local_partners.mint_rider_link(
            db,
            booking,
            order,
            existing.partner_code if existing else None,
            settings,
            revoke_existing=True,
            link_id=link_id,
        )
        access.audit(
            db,
            grant,
            "local_dispatch_rider_link_reissued",
            f"staff:{user.id}",
            {
                "booking_id": str(booking.id),
                "order_id": str(order.id),
                "reason": body.reason,
                "client_id": str(body.client_id),
            },
        )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "booking_id": str(booking.id),
        "rider_link": url,
        "expires_at": link.expires_at.isoformat(),
    }


@router.post("/bookings/{booking_id}/local-delivered")
def mark_local_delivered(
    booking_id: UUID,
    body: BookingActionBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Support override: records carrier_delivered evidence only. Never releases escrow."""
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "shipping.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    booking, order = _local_booking(db, booking_id)
    link = local_partners.active_rider_link(db, booking.id)
    if link is None:
        link, _raw, _url = local_partners.mint_rider_link(
            db, booking, order, None, settings
        )
    already = link.rider_status == "delivered"
    local_partners.record_delivery(
        db,
        link,
        settings,
        note=body.reason,
        source="admin_verified",
    )
    if not already:
        access.audit(
            db,
            grant,
            "local_dispatch_marked_delivered",
            f"staff:{user.id}",
            {
                "booking_id": str(booking.id),
                "order_id": str(order.id),
                "reason": body.reason,
                "client_id": str(body.client_id),
            },
        )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "booking_id": str(booking.id),
        "order_reference": order.reference,
        "status": "delivered",
        "source": "admin_verified",
        "escrow_released": False,
    }
