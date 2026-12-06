"""Submit-once shipping bookings and scoped canonical recovery, without order authority."""

import hashlib
import json
import re
from uuid import uuid4

from sqlalchemy import select, text

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.telemetry import observed_async
from api.v1.app.user.models.user_model import User

from . import crypto, schemas, service
from .models import ShippingBooking as Booking
from .models import ShippingBookingRead as Read
from .models import ShippingOperation as Operation
from .provider import ShippingUnavailable


def configure(config):
    service.configure(config)
    if not config.SHIPPING_BOOKING_ENABLED:
        raise ValueError("Shipping booking is disabled")


def aad(row, phase):
    return f"shipping:booking:v1:{row.id}:{row.actor_id}:{row.store_id}:{row.scope}:{row.digest}:{phase}"


def payload(row, config):
    return json.loads(
        crypto.open_text(row.encrypted_request, aad(row, "request"), config)
    )


def owned(db, actor, ident, config):
    _, store = service.owner(db, actor)
    row = db.get(Booking, ident)
    if not row or row.actor_id != actor or row.store_id != store.id:
        service.reject("Shipment booking unavailable", 404)
    return row


def view(row, config):
    request = payload(row, config)
    latest = row.encrypted_latest or row.encrypted_response
    data = (
        json.loads(
            crypto.open_text(
                latest,
                aad(row, "latest" if row.encrypted_latest else "response"),
                config,
            )
        )
        if latest
        else {}
    )
    status = (
        str(data.get("status", "")).strip().lower().replace("-", "_").replace(" ", "_")
    )
    labels = {
        "pending": "Awaiting courier confirmation",
        "confirmed": "Courier confirmed",
        "picked_up": "Carrier reports pickup",
        "in_transit": "In transit",
        "delivered": "Carrier reports delivery",
        "completed": "Carrier reports delivery",
        "cancelled": "Cancelled",
        "canceled": "Cancelled",
        "failed": "Carrier reports a failed shipment",
        "returned": "Carrier reports a return",
    }
    tracking = data.get("tracking_reference")
    tracking = (
        tracking.strip()
        if row.state in {"submitted", "verified"}
        and isinstance(tracking, str)
        and tracking.isprintable()
        and 0 < len(tracking) <= 100
        else None
    )
    from .documents import waybill

    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    courier_info = source.get("courier") if isinstance(source.get("courier"), dict) else {}
    rider_info = source.get("rider_info") if isinstance(source.get("rider_info"), dict) else {}
    raw_phone = rider_info.get("phone") or courier_info.get("phone")
    courier_phone = (
        raw_phone.strip()
        if isinstance(raw_phone, str) and raw_phone.strip() and len(raw_phone.strip()) <= 40
        else None
    )
    raw_email = courier_info.get("email")
    courier_email = (
        raw_email.strip()
        if isinstance(raw_email, str) and "@" in raw_email and len(raw_email.strip()) <= 120
        else None
    )
    raw_url = source.get("tracking_url")
    tracking_url = (
        raw_url.strip()
        if isinstance(raw_url, str) and raw_url.strip().startswith("https://") and len(raw_url.strip()) <= 500
        else None
    )

    document = waybill(row, config)
    return {
        "waybill_path": f"/api/v1/commerce/shipping/bookings/{row.id}/waybill" if document else None,
        "courier_status": labels.get(status, "Status unavailable"),
        "shipment_status": status if status in labels else None,
        "id": str(row.id),
        "quote_id": str(row.quote_id),
        "option_id": str(row.option_id),
        "order_id": str(row.order_id) if row.order_id else None,
        "tracking_reference": tracking or None,
        "tracking_url": tracking_url,
        "courier_phone": courier_phone,
        "courier_email": courier_email,
        "state": row.state,
        "environment": row.environment,
        "created_at": row.created_at,
        "checked_at": row.checked_at,
        "courier_name": request["courier_name"],
        "wallet_debit_minor": request["wallet_debit_minor"],
        "currency": "NGN",
        "can_refresh": bool(row.provider_id and row.scope == service.scope(config)),
        "message": {
            "submitting": "Booking is awaiting confirmation. Do not submit another shipment.",
            "unknown": "The booking result is uncertain. Contact support before booking again.",
            "submitted": "Booking received. Refresh to verify the shipment with the courier.",
            "verified": "Courier booking verified. This does not confirm pickup or buyer receipt.",
            "review": "Shipment details need review. Do not book the package again.",
            "rejected": "The provider rejected this booking. Review it before requesting another quote.",
        }[row.state],
    }


def reference(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"SB-[A-Za-z0-9-]{1,90}", value)
        else None
    )


def matches(raw, expected, provider_id, *, confirmed_charge=False):
    def normalize(value):
        return " ".join(value.split()).casefold() if isinstance(value, str) else None

    return (
        raw.get("provider_reference") == provider_id
        and (
            raw.get("currency") == "NGN"
            and type(raw.get("wallet_debit_minor")) is int
            and raw["wallet_debit_minor"] == expected["wallet_debit_minor"]
            or confirmed_charge
            and raw.get("wallet_debit_minor") is None
            and (
                raw.get("currency") is None
                or raw.get("financial_receipt") is False
                and raw.get("currency") == "NGN"
                or raw.get("currency") == "NGN"
                and type(raw.get("booking_fee_minor")) is int
                and raw["booking_fee_minor"] == expected["wallet_debit_minor"]
            )
        )
        and raw.get("payment_type") in {None, "wallet"}
        and raw.get("payment_status") in {None, "completed"}
        and normalize(raw.get("courier_name")) == normalize(expected["courier_name"])
        and normalize(raw.get("origin_address"))
        == normalize(expected["origin_address"])
        and normalize(raw.get("destination_address"))
        == normalize(expected["destination_address"])
    )


@observed_async("shipping.book")
async def book(factory, actor, quote_id, command, config, *, adapter=None):
    configure(config)
    if command.acknowledged is not True:
        service.reject("Confirm the shipping-wallet charge before booking", 422)
    with factory.begin() as db:
        db.get(User, actor, with_for_update=True, populate_existing=True)
        quote = service.owned(db, actor, quote_id, config, kind="quote")
        old = db.scalar(select(Booking).where(Booking.quote_id == quote.id))
        if old:
            terms = payload(old, config)
            if (
                old.order_id != command.order_id
                or old.option_id != command.option_id
                or old.scope != service.scope(config)
                or terms["wallet_debit_minor"] != command.expected_wallet_debit_minor
            ):
                service.reject(
                    "A booking already exists for this quote. Review that shipment."
                )
            return view(old, config)
        if db.scalar(
            select(Booking.id).where(
                Booking.actor_id == actor, Booking.client_id == command.client_id
            )
        ):
            service.reject("This booking command already belongs to another quote")
        service.owned(db, actor, quote_id, config, kind="quote", active=True)
        saved = json.loads(
            crypto.open_text(
                quote.encrypted_request, service.aad(quote, "request"), config
            )
        )
        body = schemas.Quote.model_validate(saved["command"])
        service.quote_request(db, actor, body, config, require_category=False)
        response = json.loads(
            crypto.open_text(
                quote.encrypted_response, service.aad(quote, "response"), config
            )
        )
        options = response["public"]["options"]
        index = next(
            (
                i
                for i, option in enumerate(options)
                if option["option_id"] == str(command.option_id)
            ),
            None,
        )
        if index is None:
            service.reject("Choose a courier option from this quote", 422)
        option = options[index]
        if option["wallet_debit_minor"] != command.expected_wallet_debit_minor:
            service.reject("The shipping charge changed. Review the quote again")
        addresses = []
        for ident in (body.origin_id, body.destination_id):
            address = db.get(Operation, ident)
            evidence = json.loads(
                crypto.open_text(
                    address.encrypted_response, service.aad(address, "response"), config
                )
            )
            source_address = evidence["raw"].get("source", {}).get("address")
            addresses.append(
                service.text(source_address, 500)
                if source_address
                else evidence["public"]["formatted_address"]
            )
        request = {
            "quote_token": response["raw"]["token"],
            "selection": response["raw"]["options"][index]["booking_parameters"],
            "courier_name": option["courier_name"],
            "wallet_debit_minor": option["wallet_debit_minor"],
            "origin_address": addresses[0],
            "destination_address": addresses[1],
        }
        if command.order_id is not None:
            from api.modules.commerce.order_models import CheckoutOrder

            order = db.get(CheckoutOrder, command.order_id, with_for_update=True, populate_existing=True)
            if not order or not saved.get("paid_root") or saved["paid_root"] != ((order.snapshot.get("fulfilment") or {}).get("terms") or {}).get("shipping_quote_id"):
                service.reject("Book this paid order using its saved MartsPlaza delivery plan")
            if (
                not order
                or order.store_id != quote.store_id
                or order.status != "paid"
                or (order.snapshot.get("fulfilment") or {}).get("method") != "delivery"
            ):
                service.reject("Order is unavailable for courier booking", 409)
            from .paid_parcels import preflight
            current = preflight(db, order)
            from .paid_scope import validate_binding, delivery_budget
            validate_binding(saved, current)
            existing_bookings = list(db.scalars(select(Booking).where(Booking.order_id == order.id)))
            if any(b.state not in {"submitted", "verified"} for b in existing_bookings):
                service.reject("An existing parcel booking needs confirmation before another label")
            spent = sum(payload(b, config)["wallet_debit_minor"] for b in existing_bookings)
            if spent + option["wallet_debit_minor"] > delivery_budget(db, order, current):
                service.reject("The remaining paid delivery budget changed. MartsPlaza must review this booking")
        lease = service.reserve(db, config)
        row = Booking(
            id=uuid4(),
            environment=quote.environment,
            quote_id=quote.id,
            actor_id=actor,
            store_id=quote.store_id,
            order_id=command.order_id,
            client_id=command.client_id,
            option_id=command.option_id,
            scope=service.scope(config),
            digest=hashlib.sha256(service.encoded(request).encode()).hexdigest(),
            state="submitting",
            created_at=utcnow(),
        )
        row.encrypted_request = crypto.seal(
            service.encoded(request), aad(row, "request"), config
        )
        db.add(row)
        ident = row.id
    api = adapter or service.adapter_for(config)
    raw, state, cooldown, provider_id = None, "unknown", 0, None
    try:
        raw = await api.book(request)
        provider_id = reference(raw.get("provider_reference"))
        state = (
            "submitted"
            if provider_id and matches(raw, request, provider_id)
            else "review"
        )
    except ShippingUnavailable as error:
        cooldown = error.retry_after
        # A POST error does not prove a debit or booking did not happen.
    except Exception:  # noqa: BLE001 -- retain the durable submit fence
        cooldown = 30
    finally:
        if adapter is None:
            await api.close()
        service.release(factory, config, lease, cooldown)
    with factory.begin() as db:
        row = db.get(Booking, ident, with_for_update=True)
        if provider_id:
            lock = hashlib.sha256((row.scope + ":" + provider_id).encode()).digest()[:8]
            db.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": int.from_bytes(lock, "big", signed=True)},
            )
            duplicate = db.scalar(
                select(Booking.id).where(
                    Booking.scope == row.scope,
                    Booking.provider_id == provider_id,
                    Booking.id != row.id,
                )
            )
            if duplicate:
                provider_id, state = None, "review"
        row.state, row.provider_id = state, provider_id
        if raw is not None:
            row.encrypted_response = crypto.seal(
                service.encoded(raw), aad(row, "response"), config
            )
    # Authorization changes during network I/O must not roll back provider evidence.
    with factory() as db:
        return view(owned(db, actor, ident, config), config)


@observed_async("shipping.refresh")
async def _refresh(factory, actor, ident, config, *, adapter=None):
    service.configure(config)
    with factory.begin() as db:
        if actor is not None:
            db.get(User, actor, with_for_update=True, populate_existing=True)
        row = (
            owned(db, actor, ident, config)
            if actor is not None
            else db.get(Booking, ident)
        )
        if not row or row.scope != service.scope(config) or not row.provider_id:
            service.reject(
                "A known booking reference in the current provider account is required for recovery"
            )
        request, provider_id = payload(row, config), row.provider_id
        created = (
            json.loads(
                crypto.open_text(row.encrypted_response, aad(row, "response"), config)
            )
            if row.encrypted_response
            else {}
        )
        confirmed_charge = matches(created, request, provider_id)
        lease = service.reserve(db, config)
        claim = row.read_claim = uuid4()
    api = adapter or service.adapter_for(config)
    raw, outcome, cooldown = None, "unavailable", 0
    try:
        raw = await api.shipment(provider_id)
        outcome = (
            "verified"
            if matches(raw, request, provider_id, confirmed_charge=confirmed_charge)
            else "review"
        )
    except ShippingUnavailable as error:
        cooldown = error.retry_after
    except Exception:  # noqa: BLE001 -- read failure never authorizes another POST
        cooldown = 30
    finally:
        if adapter is None:
            await api.close()
        service.release(factory, config, lease, cooldown)
    applied = False
    observation_id = uuid4()
    with factory.begin() as db:
        row = db.get(Booking, ident, with_for_update=True)
        observation = Read(
            id=observation_id, booking_id=ident, created_at=utcnow(), outcome=outcome
        )
        if raw is not None:
            observation.encrypted_response = crypto.seal(
                service.encoded(raw), aad(row, "read:" + str(observation.id)), config
            )
        db.add(observation)
        if row.read_claim == claim:
            applied = outcome == "verified"
            row.checked_at, row.read_claim = utcnow(), None
            if raw is not None:
                row.state = outcome
                row.encrypted_latest = crypto.seal(
                    service.encoded(raw), aad(row, "latest"), config
                )
    if applied:
        from .pickup import reconcile, reconcile_delivery

        reconcile(factory, ident, observation_id, config)
        reconcile_delivery(factory, ident, observation_id, config)
    with factory() as db:
        row = (
            owned(db, actor, ident, config)
            if actor is not None
            else db.get(Booking, ident)
        )
        return {**view(row, config), "refresh_outcome": outcome}


async def refresh(factory, actor, ident, config, *, adapter=None):
    return await _refresh(factory, actor, ident, config, adapter=adapter)


async def refresh_system(factory, ident, config, *, adapter=None):
    """Internal scoped lookup only; never exposed as a caller-selectable HTTP mode."""
    return await _refresh(factory, None, ident, config, adapter=adapter)


@observed_async("shipping.order_booking")
async def auto_ship_order(factory, actor, order_id, config, *, adapter=None):
    from .paid_parcels import ship
    return await ship(factory, actor, order_id, config, adapter=adapter)
