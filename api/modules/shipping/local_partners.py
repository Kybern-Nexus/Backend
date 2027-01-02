"""Configurable local partner dispatch (Simbi Logistics), WhatsApp handoff & zero-login rider links."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import timedelta
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.ledger import digest as ledger_digest
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import (
    FulfilmentControl,
    FulfilmentEvent,
    LifecycleEvent,
    OrderFulfilment,
)
from api.modules.shipping import crypto, service
from api.modules.shipping.local_dispatch_models import (
    ShippingLocalPartner,
    ShippingRiderLink,
)
from api.modules.shipping.models import ShippingBooking
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

DEFAULT_PARTNER_CODE = "simbi_ondo"
RIDER_LINK_TTL_DAYS = 7
MAX_CODE_ATTEMPTS = 5
_E164_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
_CODE_RE = re.compile(r"^[0-9]{6}$")
_PARTNER_CACHE: dict[str, tuple[float, dict | None]] = {}
_CACHE_TTL_SECONDS = 30.0


def invalidate_cache(partner_code: str | None = None) -> None:
    if partner_code is None:
        _PARTNER_CACHE.clear()
    else:
        _PARTNER_CACHE.pop(partner_code, None)


def _rider_token_aad(link_id: UUID, booking_id: UUID) -> str:
    return f"shipping:rider-link:v1:{link_id}:{booking_id}"


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def rider_url_for(raw_token: str, config=None) -> str:
    cfg = config or settings
    base = (getattr(cfg, "FRONTEND_URL", None) or "https://martsplaza.com").rstrip("/")
    return f"{base}/dispatch/{raw_token}"


def local_delivery_code(order_id: UUID, booking_id: UUID) -> str:
    """Deterministic 6-digit handover PIN derived from server secret (never stored in plaintext)."""
    mac = hmac.new(
        settings.SECRET_KEY.get_secret_value().encode("utf-8"),
        f"local-delivery-pin-v1:{order_id}:{booking_id}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    number = int.from_bytes(mac[:4], "big") % 1_000_000
    return f"{number:06d}"


def validate_e164(phone: str | None, field_name: str = "phone") -> str | None:
    if phone is None:
        return None
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    if not cleaned:
        return None
    if cleaned.startswith("0") and len(cleaned) == 11 and cleaned.isdigit():
        cleaned = "+234" + cleaned[1:]
    if not _E164_RE.fullmatch(cleaned):
        raise HTTPException(
            422,
            f"Enter a valid E.164 {field_name} (for example +2348012345678).",
        )
    return cleaned


def partner_to_dict(row: ShippingLocalPartner) -> dict:
    return {
        "partner_code": row.partner_code,
        "display_name": row.display_name,
        "enabled": bool(row.enabled),
        "routing_mode": row.routing_mode,
        "whatsapp_phone": row.whatsapp_phone,
        "support_phone": row.support_phone,
        "state": row.state,
        "pricing_mode": row.pricing_mode,
        "flat_rate_minor": int(row.flat_rate_minor) if row.flat_rate_minor is not None else None,
        "zones": list(row.zones or []),
        "default_eta": row.default_eta,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _norm_state(value: str | None) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def get_partner(db: Session, partner_code: str = DEFAULT_PARTNER_CODE) -> ShippingLocalPartner | None:
    return db.get(ShippingLocalPartner, partner_code)


def list_partners(db: Session) -> list[ShippingLocalPartner]:
    return list(
        db.scalars(
            select(ShippingLocalPartner).order_by(ShippingLocalPartner.partner_code.asc())
        )
    )


def find_matching_partner(
    db: Session,
    origin_addr: dict,
    dest_addr: dict,
    *,
    require_enabled: bool = True,
) -> ShippingLocalPartner | None:
    orig_state = _norm_state(origin_addr.get("state"))
    dest_state = _norm_state(dest_addr.get("state"))
    if not orig_state or orig_state != dest_state:
        return None
    for row in list_partners(db):
        if require_enabled and not row.enabled:
            continue
        if _norm_state(row.state) == orig_state:
            return row
    return None


def _resolve_rate(
    partner: ShippingLocalPartner,
    origin_addr: dict,
    dest_addr: dict,
) -> tuple[int, str] | None:
    default_eta = partner.default_eta or "Same day – 24 hours"
    if partner.pricing_mode == "flat":
        if partner.flat_rate_minor is None or int(partner.flat_rate_minor) <= 0:
            return None
        return int(partner.flat_rate_minor), default_eta

    zones = list(partner.zones or [])
    orig_city = _norm_state(origin_addr.get("city"))
    dest_city = _norm_state(dest_addr.get("city"))
    dest_line = _norm_state(dest_addr.get("line"))
    wildcard_zone = None
    for zone in zones:
        if not isinstance(zone, dict):
            continue
        rate_minor = zone.get("rate_minor")
        if type(rate_minor) is not int or rate_minor <= 0:
            continue
        keywords = [
            str(k).strip().casefold()
            for k in (zone.get("match_keywords") or [])
            if str(k).strip()
        ]
        if "*" in keywords:
            wildcard_zone = (rate_minor, str(zone.get("eta") or default_eta))
            continue
        if any(kw in dest_city or kw in dest_line for kw in keywords) and (
            not orig_city or any(kw in orig_city for kw in keywords) or not wildcard_zone
        ):
            return rate_minor, str(zone.get("eta") or default_eta)
    return wildcard_zone


def quote_for_route(
    db: Session,
    origin_addr: dict,
    dest_addr: dict,
    ident: UUID,
    index: int,
    *,
    partner: ShippingLocalPartner | None = None,
) -> tuple[dict, dict] | None:
    """Return (meta_dict, checkout_option_dict) for an active partner, or None.

    Local partner dispatch charges one flat/zone trip fee per store order (one
    rider pickup), so parcel 0 carries the full fee and secondary parcels
    (index > 0) carry 0 minor units.
    """
    row = partner or find_matching_partner(db, origin_addr, dest_addr, require_enabled=True)
    if row is None or not row.enabled:
        return None
    resolved = _resolve_rate(row, origin_addr, dest_addr)
    if resolved is None:
        return None
    fee_minor, eta = resolved
    parcel_fee_minor = fee_minor if index == 0 else 0
    option = {
        "option_id": str(uuid5(ident, f"local-partner-{row.partner_code}-{index}")),
        "courier_name": row.display_name,
        "partner_code": row.partner_code,
        "service_type": "pickup",
        "customer_rate_minor": parcel_fee_minor,
        "wallet_debit_minor": parcel_fee_minor,
        "currency": "NGN",
        "delivery_estimate": eta,
        "pickup_estimate": "Within 24 hours",
    }
    meta = {
        "fallback": "ondo_local",
        "partner_code": row.partner_code,
        "partner_name": row.display_name,
    }
    return meta, option


def is_local_dispatch_raw(raw: object) -> bool:
    return isinstance(raw, dict) and raw.get("fallback") == "ondo_local"


def is_local_dispatch_booking(row: ShippingBooking | None) -> bool:
    if row is None or not row.provider_id:
        return False
    return row.provider_id.startswith(("ONDO-", "SIMBI-", "LOCAL-"))


def _parcel_summary(order: CheckoutOrder) -> str:
    items = (order.snapshot or {}).get("items") or []
    if not items:
        return f"Order {order.reference}"
    total_qty = 0
    names = []
    for item in items:
        qty_raw = item.get("quantity", 1)
        try:
            qty_num = float(qty_raw)
            total_qty += int(qty_num) if qty_num.is_integer() else 1
        except (TypeError, ValueError):
            total_qty += 1
        name = str(item.get("product_name") or "").strip()
        if name and len(names) < 3:
            names.append(name)
    label = f"{total_qty} item{'s' if total_qty != 1 else ''}"
    if names:
        suffix = f" (+{len(items) - len(names)} more)" if len(items) > len(names) else ""
        return f"{label}: {', '.join(names)}{suffix}"
    return label


def _format_address(addr: dict | None) -> str:
    if not isinstance(addr, dict):
        return "Address on file"
    parts = [
        str(addr.get("line") or "").strip(),
        str(addr.get("city") or "").strip(),
        str(addr.get("state") or "").strip(),
    ]
    return ", ".join(p for p in parts if p) or "Address on file"


def _frozen_addresses(db: Session, order: CheckoutOrder) -> tuple[dict, dict] | None:
    """Pickup/delivery addresses frozen at the paid checkout quote (authoritative, includes phones)."""
    try:
        from api.modules.shipping.models import ShippingOperation
        from api.modules.shipping.paid_parcels import saved

        terms = ((order.snapshot or {}).get("fulfilment") or {}).get("terms") or {}
        root_id = terms.get("shipping_quote_id")
        root = db.get(ShippingOperation, UUID(root_id)) if root_id else None
        if root is None:
            return None
        request = saved(root, "request", settings)
        origin = (request.get("packing") or {}).get("origin") or {}
        dest = (request.get("command") or {}).get("address") or {}
        if isinstance(origin, dict) and isinstance(dest, dict) and origin and dest:
            return origin, dest
    except Exception:
        return None
    return None


def _contacts_for_order(db: Session, order: CheckoutOrder) -> tuple[dict, dict]:
    frozen = _frozen_addresses(db, order)
    if frozen is not None:
        origin, dest = frozen
        store = db.get(Store, order.store_id)
        return (
            {
                "name": getattr(store, "store_name", None)
                or str(origin.get("recipient") or "Merchant store"),
                "address": _format_address(origin),
                "phone": str(origin.get("phone") or "").strip() or "Unavailable",
            },
            {
                "name": str(dest.get("recipient") or "Buyer").strip() or "Buyer",
                "address": _format_address(dest),
                "phone": str(dest.get("phone") or "").strip() or "Unavailable",
            },
        )
    return _contacts_fallback(db, order)


def _contacts_fallback(db: Session, order: CheckoutOrder) -> tuple[dict, dict]:
    store = db.get(Store, order.store_id)
    merchant = db.get(User, store.owner_id) if store else None
    buyer = db.get(User, order.buyer_id)
    fulfilment = (order.snapshot or {}).get("fulfilment") or {}
    dest_addr = fulfilment.get("address") or {}
    if not isinstance(dest_addr, dict):
        dest_addr = {}

    origin_addr: dict = {}
    from api.modules.shipping.models import ShippingStoreSettings

    s_settings = db.get(ShippingStoreSettings, order.store_id) if order.store_id else None
    if s_settings and isinstance(s_settings.config, dict):
        origin_addr = s_settings.config.get("origin") or s_settings.config.get("address") or {}
    pickup_address = (
        _format_address(origin_addr)
        if origin_addr
        else ", ".join(
            p
            for p in [
                str(getattr(store, "address", "") or "").strip(),
                str(getattr(store, "location", "") or "").strip(),
            ]
            if p
        )
        or "Store address on file"
    )
    pickup_phone = str(
        origin_addr.get("phone")
        or getattr(store, "phone_number", None)
        or getattr(merchant, "phone_number", None)
        or ""
    ).strip()
    pickup = {
        "name": getattr(store, "store_name", None) or "Merchant store",
        "address": pickup_address,
        "phone": pickup_phone or "Unavailable",
    }

    buyer_name = str(
        dest_addr.get("recipient")
        or " ".join(
            p
            for p in [
                str(getattr(buyer, "first_name", "") or "").strip(),
                str(getattr(buyer, "last_name", "") or "").strip(),
            ]
            if p
        )
        or "Buyer"
    ).strip()
    delivery_phone = str(
        dest_addr.get("phone") or getattr(buyer, "phone_number", None) or ""
    ).strip()
    delivery = {
        "name": buyer_name,
        "address": _format_address(dest_addr),
        "phone": delivery_phone or "Unavailable",
    }
    return pickup, delivery


def active_rider_link(db: Session, booking_id: UUID) -> ShippingRiderLink | None:
    return db.scalar(
        select(ShippingRiderLink)
        .where(
            ShippingRiderLink.booking_id == booking_id,
            ShippingRiderLink.revoked_at.is_(None),
        )
        .order_by(ShippingRiderLink.created_at.desc())
        .limit(1)
    )


def mint_rider_link(
    db: Session,
    booking_row: ShippingBooking,
    order: CheckoutOrder,
    partner_code: str | None,
    config,
    *,
    revoke_existing: bool = False,
    link_id: UUID | None = None,
    now=None,
) -> tuple[ShippingRiderLink, str, str]:
    now = now or utcnow()
    existing = list(
        db.scalars(
            select(ShippingRiderLink).where(
                ShippingRiderLink.booking_id == booking_row.id,
                ShippingRiderLink.revoked_at.is_(None),
            )
        )
    )
    if existing and not revoke_existing:
        link = existing[0]
        raw_token = crypto.open_text(
            link.encrypted_token, _rider_token_aad(link.id, booking_row.id), config
        )
        return link, raw_token, rider_url_for(raw_token, config)

    # Preserve operational progress when reissuing a rider link.
    prior = existing[0] if existing else None
    for old in existing:
        old.revoked_at = now

    link_id = link_id or uuid4()
    raw_token = secrets.token_urlsafe(32)
    link = ShippingRiderLink(
        id=link_id,
        booking_id=booking_row.id,
        order_id=order.id,
        partner_code=partner_code or DEFAULT_PARTNER_CODE,
        token_hash=hash_token(raw_token),
        encrypted_token=crypto.seal(
            raw_token, _rider_token_aad(link_id, booking_row.id), config
        ),
        rider_status=prior.rider_status if prior else "awaiting_pickup",
        rider_name=prior.rider_name if prior else None,
        rider_phone=prior.rider_phone if prior else None,
        delivery_note=prior.delivery_note if prior else None,
        handover_code_verified=prior.handover_code_verified if prior else None,
        code_attempts=prior.code_attempts if prior else 0,
        picked_up_at=prior.picked_up_at if prior else None,
        delivered_at=prior.delivered_at if prior else None,
        delivered_by_source=prior.delivered_by_source if prior else None,
        expires_at=now + timedelta(days=RIDER_LINK_TTL_DAYS),
        revoked_at=None,
        created_at=now,
    )
    db.add(link)
    db.flush()
    return link, raw_token, rider_url_for(raw_token, config)


def build_whatsapp_payload(
    db: Session,
    order: CheckoutOrder,
    partner: ShippingLocalPartner | None,
    rider_url: str,
) -> tuple[str | None, str]:
    pickup, delivery = _contacts_for_order(db, order)
    summary = _parcel_summary(order)
    partner_name = partner.display_name if partner else "Local Dispatch"
    lines = [
        f"MartsPlaza Dispatch Request ({partner_name})",
        f"Order Ref: {order.reference}",
        f"Parcel: {summary}",
        "",
        "PICKUP (Sender):",
        f"Store: {pickup['name']}",
        f"Address: {pickup['address']}",
        f"Phone: {pickup['phone']}",
        "",
        "DELIVERY (Receiver):",
        f"Name: {delivery['name']}",
        f"Address: {delivery['address']}",
        f"Phone: {delivery['phone']}",
        "",
        "Rider update link (tap when picked up & delivered):",
        rider_url,
        "",
        "At delivery: 1) Ask the buyer for their 6-digit handover code and enter it in the link above. 2) Once verified, ask the buyer to tap Confirm Receipt in MartsPlaza.",
    ]
    text = "\n".join(lines)
    whatsapp_url = None
    if partner and partner.whatsapp_phone:
        digits = re.sub(r"[^0-9]", "", partner.whatsapp_phone)
        if digits:
            whatsapp_url = f"https://wa.me/{digits}?text={quote(text)}"
    return whatsapp_url, text


def merchant_local_dispatch(
    db: Session, booking_row: ShippingBooking, config
) -> dict | None:
    if not is_local_dispatch_booking(booking_row) or not booking_row.order_id:
        return None
    link = active_rider_link(db, booking_row.id)
    if link is None:
        return None
    order = db.get(CheckoutOrder, booking_row.order_id)
    if order is None:
        return None
    partner = get_partner(db, link.partner_code or DEFAULT_PARTNER_CODE)
    raw_token = crypto.open_text(
        link.encrypted_token, _rider_token_aad(link.id, booking_row.id), config
    )
    rider_url = rider_url_for(raw_token, config)
    whatsapp_url, whatsapp_text = build_whatsapp_payload(db, order, partner, rider_url)
    return {
        "partner_code": link.partner_code or DEFAULT_PARTNER_CODE,
        "partner_name": partner.display_name if partner else "Ondo Local Dispatch",
        "whatsapp_url": whatsapp_url,
        "whatsapp_text": whatsapp_text,
        "rider_link": rider_url,
        "rider_status": link.rider_status,
        "picked_up_at": link.picked_up_at.isoformat() if link.picked_up_at else None,
        "delivered_at": link.delivered_at.isoformat() if link.delivered_at else None,
        "handover_code_verified": link.handover_code_verified,
        "support_phone": (partner.support_phone or partner.whatsapp_phone)
        if partner is not None
        else None,
    }


def buyer_local_dispatch(db: Session, order: CheckoutOrder, config=None) -> dict | None:
    booking_row = db.scalar(
        select(ShippingBooking)
        .where(
            ShippingBooking.order_id == order.id,
            ShippingBooking.state == "verified",
        )
        .order_by(ShippingBooking.created_at.desc())
        .limit(1)
    )
    if not is_local_dispatch_booking(booking_row):
        return None
    link = active_rider_link(db, booking_row.id)
    if link is None:
        return None
    partner = get_partner(db, link.partner_code or DEFAULT_PARTNER_CODE)
    code: str | None = None
    if link.rider_status != "delivered":
        fulfilment = db.get(OrderFulfilment, order.id)
        if link.rider_status == "picked_up" or (
            fulfilment is not None and fulfilment.state == "dispatched"
        ):
            code = local_delivery_code(order.id, booking_row.id)
    support_phone = None
    if partner is not None and link.rider_status in {"picked_up", "delivered"}:
        support_phone = partner.support_phone or partner.whatsapp_phone
    return {
        "partner_name": partner.display_name if partner else "Ondo Local Dispatch",
        "rider_status": link.rider_status,
        "picked_up_at": link.picked_up_at.isoformat() if link.picked_up_at else None,
        "delivered_at": link.delivered_at.isoformat() if link.delivered_at else None,
        "delivery_code": code,
        "support_phone": support_phone,
    }


def resolve_token(db: Session, raw_token: str, *, now=None) -> ShippingRiderLink:
    now = now or utcnow()
    if not raw_token or len(raw_token) < 20 or len(raw_token) > 128:
        raise HTTPException(404, "Dispatch link unavailable", headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex, nofollow"})
    link = db.scalar(
        select(ShippingRiderLink).where(
            ShippingRiderLink.token_hash == hash_token(raw_token.strip())
        )
    )
    if (
        link is None
        or link.revoked_at is not None
        or link.expires_at <= now
    ):
        raise HTTPException(404, "Dispatch link unavailable", headers={"Cache-Control": "no-store, private", "X-Robots-Tag": "noindex, nofollow"})
    return link


def rider_view(db: Session, link: ShippingRiderLink) -> dict:
    order = db.get(CheckoutOrder, link.order_id)
    if order is None:
        raise HTTPException(404, "Dispatch link unavailable")
    partner = get_partner(db, link.partner_code or DEFAULT_PARTNER_CODE)
    pickup, delivery = _contacts_for_order(db, order)
    return {
        "order_reference": order.reference,
        "partner_name": partner.display_name if partner else "Ondo Local Dispatch",
        "status": link.rider_status,
        "pickup": pickup,
        "delivery": delivery,
        "parcel_summary": _parcel_summary(order),
        "picked_up_at": link.picked_up_at.isoformat() if link.picked_up_at else None,
        "delivered_at": link.delivered_at.isoformat() if link.delivered_at else None,
        "handover_code_verified": link.handover_code_verified,
        "expires_at": link.expires_at.isoformat(),
    }


def _update_booking_status(
    db: Session, booking_row: ShippingBooking, status: str, now, config
) -> None:
    partner = get_partner(db, DEFAULT_PARTNER_CODE)
    req = {}
    try:
        import json

        req = json.loads(
            crypto.open_text(
                booking_row.encrypted_request,
                f"shipping:booking:v1:{booking_row.id}:{booking_row.actor_id}:{booking_row.store_id}:{booking_row.scope}:{booking_row.digest}:request",
                config,
            )
        )
    except Exception:
        req = {}
    courier_name = req.get("courier_name") or (
        partner.display_name if partner else "Ondo Local Dispatch"
    )
    latest_payload = {
        "status": status,
        "tracking_reference": booking_row.provider_id or "",
        "courier_name": courier_name,
        "source": {"courier_name": courier_name},
    }
    import json

    booking_row.encrypted_latest = crypto.seal(
        json.dumps(latest_payload, separators=(",", ":"), sort_keys=True),
        f"shipping:booking:v1:{booking_row.id}:{booking_row.actor_id}:{booking_row.store_id}:{booking_row.scope}:{booking_row.digest}:latest",
        config,
    )
    booking_row.checked_at = now


def _ensure_dispatched_for_local_rider(
    db: Session,
    order: CheckoutOrder,
    booking_row: ShippingBooking,
    link: ShippingRiderLink,
    carrier_name: str,
    now,
    *,
    notify: bool = True,
) -> OrderFulfilment | None:
    """Advance packed local-dispatch orders to dispatched when the rider confirms pickup/delivery."""
    from api.modules.commerce import fulfilment_scope
    from api.modules.notifications.order_updates import publish as publish_order_update

    fulfilment = db.get(OrderFulfilment, order.id, with_for_update=True)
    if fulfilment is None or fulfilment.method != "delivery":
        return fulfilment
    if fulfilment.state == "packed":
        fulfilment.state = "dispatched"
        fulfilment.revision += 1
        existing_dispatch = db.scalar(
            select(FulfilmentEvent).where(
                FulfilmentEvent.order_id == order.id,
                FulfilmentEvent.kind == "dispatched",
            )
        )
        if existing_dispatch is None:
            packed = fulfilment_scope.latest(db, order.id)
            facts = {
                "source": "carrier_reported",
                "carrier": carrier_name,
                "tracking_reference": booking_row.provider_id or "",
                "packing_id": str(packed.id) if packed else None,
            }
            ev = FulfilmentEvent(
                order_id=order.id,
                client_id=uuid5(order.id, f"rider-pickup:{link.id}"),
                kind="dispatched",
                fingerprint=ledger_digest(facts),
                data=facts,
                occurred_at=now,
            )
            db.add(ev)
            db.flush()
            if notify:
                publish_order_update(db, ev)
    return fulfilment


def record_pickup(
    db: Session,
    link: ShippingRiderLink,
    config,
    *,
    rider_name: str | None = None,
    rider_phone: str | None = None,
    now=None,
) -> dict:
    now = now or utcnow()
    locked = db.get(ShippingRiderLink, link.id, with_for_update=True)
    if locked.rider_status in {"picked_up", "delivered"}:
        return rider_view(db, locked)

    order = db.get(CheckoutOrder, locked.order_id, with_for_update=True)
    booking_row = db.get(ShippingBooking, locked.booking_id, with_for_update=True)
    if not order or not booking_row:
        raise HTTPException(404, "Dispatch link unavailable")

    partner = get_partner(db, locked.partner_code or DEFAULT_PARTNER_CODE)
    carrier_name = partner.display_name if partner else "Ondo Local Dispatch"
    locked.rider_status = "picked_up"
    locked.picked_up_at = now
    if rider_name:
        locked.rider_name = rider_name.strip()[:120]
    if rider_phone:
        locked.rider_phone = rider_phone.strip()[:32]
    _update_booking_status(db, booking_row, "picked_up", now, config)
    _ensure_dispatched_for_local_rider(
        db, order, booking_row, locked, carrier_name, now, notify=True
    )

    db.flush()
    return rider_view(db, locked)


def record_delivery(
    db: Session,
    link: ShippingRiderLink,
    config,
    *,
    handover_code: str | None = None,
    note: str | None = None,
    source: str = "rider_link",
    now=None,
) -> dict:
    """Record carrier_delivered evidence. NEVER releases escrow or creates ReleaseReview."""
    from api.modules.commerce import fulfilment_scope
    from api.modules.commerce.receipt_reminders import schedule as schedule_reminders
    from api.modules.notifications.order_updates import publish as publish_order_update

    now = now or utcnow()
    locked = db.get(ShippingRiderLink, link.id, with_for_update=True)
    if locked.rider_status == "delivered":
        return rider_view(db, locked)

    order = db.get(CheckoutOrder, locked.order_id, with_for_update=True)
    booking_row = db.get(ShippingBooking, locked.booking_id, with_for_update=True)
    if not order or not booking_row:
        raise HTTPException(404, "Dispatch link unavailable")

    clean_code = (handover_code or "").strip() or None
    clean_note = (note or "").strip()[:500] or None
    verified = False

    if source == "rider_link":
        if locked.rider_status != "picked_up":
            raise HTTPException(422, "Confirm pickup before marking this parcel delivered.")
        if clean_code is not None:
            if not _CODE_RE.fullmatch(clean_code):
                raise HTTPException(422, "Delivery code must be exactly 6 digits.")
            if locked.code_attempts >= MAX_CODE_ATTEMPTS:
                raise HTTPException(
                    429,
                    "Too many invalid delivery code attempts. Mark delivered with a note instead.",
                )
            expected = local_delivery_code(order.id, booking_row.id)
            if not hmac.compare_digest(clean_code, expected):
                locked.code_attempts += 1
                db.commit()
                raise HTTPException(422, "That 6-digit delivery code does not match.")
            verified = True
        elif not clean_note or len(clean_note) < 3:
            raise HTTPException(
                422,
                "Add a short delivery note when marking delivered without the buyer's 6-digit code.",
            )
    else:
        verified = False

    partner = get_partner(db, locked.partner_code or DEFAULT_PARTNER_CODE)
    carrier_name = partner.display_name if partner else "Ondo Local Dispatch"

    locked.rider_status = "delivered"
    locked.delivered_at = now
    if locked.picked_up_at is None:
        locked.picked_up_at = now
    locked.delivery_note = clean_note
    locked.handover_code_verified = verified
    locked.delivered_by_source = source
    _update_booking_status(db, booking_row, "delivered", now, config)

    fulfilment = _ensure_dispatched_for_local_rider(
        db, order, booking_row, locked, carrier_name, now, notify=False
    )

    existing_delivered = db.scalar(
        select(LifecycleEvent).where(
            LifecycleEvent.order_id == order.id,
            LifecycleEvent.kind == "carrier_delivered",
        )
    )
    if existing_delivered is not None:
        # Buyer receipt may already be open (dispatched local orders); still notify and remind.
        publish_order_update(db, existing_delivered)
        schedule_reminders(db, existing_delivered)
    if existing_delivered is None and fulfilment is not None:
        packed = fulfilment_scope.latest(db, order.id)
        if packed and packed.quantities:
            item_quantities = dict(packed.quantities)
            scope_version = str(packed.scope_version)
        else:
            item_quantities = {
                str(i.id): str(i.quantity)
                for i in db.scalars(
                    select(LedgerItem)
                    .where(LedgerItem.order_id == order.id)
                    .order_by(LedgerItem.id)
                )
                if i.quantity > 0
            }
            scope_version = str(
                uuid5(
                    fulfilment_scope.NAMESPACE,
                    ledger_digest([str(order.id), item_quantities]),
                )
            )
        control = db.get(FulfilmentControl, order.id, with_for_update=True)
        if control is None:
            control = FulfilmentControl(order_id=order.id, revision=0, failed_attempts=0)
            db.add(control)
            db.flush()
        control.revision += 1
        facts = {
            "item_ids": list(item_quantities),
            "item_quantities": item_quantities,
            "scope_version": scope_version,
            "receipt_confirmed": False,
            "funds_released": False,
            "source": "admin_verified" if source == "admin_verified" else "local_partner_rider",
            "booking_id": str(booking_row.id),
            "carrier": carrier_name,
            "tracking_reference": booking_row.provider_id or "",
            "handover_code_verified": verified,
        }
        event = LifecycleEvent(
            order_id=order.id,
            client_id=uuid5(order.id, f"local-delivered:{locked.id}"),
            sequence=control.revision,
            kind="carrier_delivered",
            fingerprint=ledger_digest(facts),
            data=facts,
            occurred_at=now,
        )
        db.add(event)
        db.flush()
        publish_order_update(db, event)
        schedule_reminders(db, event)

    db.flush()
    return rider_view(db, locked)
