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
    return {
        "courier_status": labels.get(status, "Status unavailable"),
        "id": str(row.id),
        "quote_id": str(row.quote_id),
        "option_id": str(row.option_id),
        "order_id": str(row.order_id) if row.order_id else None,
        "tracking_reference": row.provider_id if row.state in {"submitted", "verified"} else None,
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
                old.option_id != command.option_id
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

            order = db.get(CheckoutOrder, command.order_id)
            if (
                not order
                or order.store_id != quote.store_id
                or order.status != "paid"
                or (order.snapshot.get("fulfilment") or {}).get("method") != "delivery"
            ):
                service.reject("Order is unavailable for courier booking", 409)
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
    with factory.begin() as db:
        row = db.get(Booking, ident, with_for_update=True)
        observation = Read(
            id=uuid4(), booking_id=ident, created_at=utcnow(), outcome=outcome
        )
        if raw is not None:
            observation.encrypted_response = crypto.seal(
                service.encoded(raw), aad(row, "read:" + str(observation.id)), config
            )
        db.add(observation)
        if row.read_claim == claim:
            row.checked_at, row.read_claim = utcnow(), None
            if raw is not None:
                row.state = outcome
                row.encrypted_latest = crypto.seal(
                    service.encoded(raw), aad(row, "latest"), config
                )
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


async def auto_ship_order(factory, actor, order_id, config, *, adapter=None):
    """Automatically validate addresses, quote, and book Shipbubble for a paid delivery order."""
    from datetime import timedelta
    from decimal import Decimal
    from sqlalchemy import select
    from api.modules.commerce.order_models import CheckoutOrder
    from api.v1.app.user.models.user_model import User

    with factory() as db:
        _, store = service.owner(db, actor)
        order = db.get(CheckoutOrder, order_id)
        if (
            not order
            or order.store_id != store.id
            or order.status != "paid"
            or (order.snapshot.get("fulfilment") or {}).get("method") != "delivery"
        ):
            service.reject("Order is unavailable for courier booking", 409)
        existing = db.scalar(
            select(Booking)
            .where(Booking.order_id == order.id, Booking.store_id == store.id)
            .order_by(Booking.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            return view(existing, config)
        seller = db.get(User, actor)
        fulfilment_info = order.snapshot.get("fulfilment") or {}
        dest_addr = fulfilment_info.get("address") or {}
        terms = fulfilment_info.get("terms") or {}
        items = order.snapshot.get("items") or []
        preferred_courier = (terms.get("courier_name") or "").strip().lower()
        store_name = (getattr(store, "store_name", None) or "MartsPlaza Store")[:80]
        origin_line = (getattr(store, "address", None) or getattr(store, "location", None) or "Lagos, Nigeria").strip()
        if len(origin_line) < 8:
            origin_line = f"{origin_line}, Nigeria"
        origin_city = (getattr(store, "location", None) or "Lagos").strip()[:100]
        if len(origin_city) < 2:
            origin_city = "Lagos"
        origin_state = (getattr(store, "discovery_state", None) or "Lagos").strip()[:100]
        if len(origin_state) < 2:
            origin_state = "Lagos"
        origin_phone = (getattr(seller, "phone", None) or getattr(seller, "phone_number", None) or "08030000000").strip()
        dest_line = (dest_addr.get("line") or "").strip()
        dest_city = (dest_addr.get("city") or "").strip()
        dest_state = (dest_addr.get("state") or "").strip()
        dest_phone = (dest_addr.get("phone") or "08030000001").strip()
        dest_label = (dest_addr.get("recipient") or f"Order {order.reference}")[:80]
        if not dest_line or not dest_city or not dest_state:
            service.reject("Delivery address is incomplete for courier booking", 422)
        package_items = [
            schemas.PackageItem(
                name=(item.get("product_name") or "Order item")[:100],
                description=(item.get("variant_name") or item.get("product_name") or "Marketplace item")[:300],
                unit_weight_kg=Decimal("1.5"),
                unit_amount_minor=max(1, int(item.get("unit_price_minor") or item.get("total_minor") or 100)),
                quantity=max(1, int(item.get("quantity") or 1)),
            )
            for item in (items[:20] or [{"product_name": f"Order {order.reference}", "total_minor": order.snapshot.get("known_total_minor", 1000)}])
        ]

    import asyncio
    from fastapi import HTTPException

    async def _paced(fn):
        delay = max(1.0, float(getattr(config, "SHIPPING_API_MIN_INTERVAL_SECONDS", 1) or 1) + 0.25)
        for attempt in range(4):
            try:
                return await fn()
            except HTTPException as exc:
                if exc.status_code != 429 or attempt == 3:
                    raise
                await asyncio.sleep(delay)

    origin_res = await _paced(
        lambda: service.prepare(
            factory,
            actor,
            "address",
            schemas.Address(
                client_id=uuid4(),
                acknowledged=True,
                purpose="origin",
                label=store_name,
                line=origin_line[:300],
                city=origin_city,
                state=origin_state,
                country="NG",
                phone=origin_phone,
            ),
            config,
            adapter=adapter,
        )
    )
    if origin_res.get("state") != "complete":
        service.reject(origin_res.get("message") or "Could not validate store pickup address", 422)

    dest_res = await _paced(
        lambda: service.prepare(
            factory,
            actor,
            "address",
            schemas.Address(
                client_id=uuid4(),
                acknowledged=True,
                purpose="destination",
                label=dest_label,
                line=dest_line[:300],
                city=dest_city[:100],
                state=dest_state[:100],
                country="NG",
                phone=dest_phone,
            ),
            config,
            adapter=adapter,
        )
    )
    if dest_res.get("state") != "complete":
        service.reject(dest_res.get("message") or "Could not validate buyer delivery address", 422)

    cats = await _paced(lambda: service.categories(factory, actor, config, adapter=adapter))
    if not cats:
        service.reject("No shipping categories available", 502)
    category_id = int(cats[0]["id"])
    pickup_date = (utcnow() + timedelta(days=1)).date()
    quote_res = await _paced(
        lambda: service.prepare(
            factory,
            actor,
            "quote",
            schemas.Quote(
                client_id=uuid4(),
                acknowledged=True,
                origin_id=origin_res["id"],
                destination_id=dest_res["id"],
                category_id=category_id,
                pickup_date=pickup_date,
                package_items=package_items,
                dimensions_cm=schemas.Dimensions(
                    length=Decimal("20"), width=Decimal("15"), height=Decimal("10")
                ),
                service_type="pickup",
            ),
            config,
            adapter=adapter,
        )
    )
    options = (quote_res.get("result") or {}).get("options") or []
    if quote_res.get("state") != "complete" or not options:
        service.reject(quote_res.get("message") or "No live courier options available for this order", 422)
    selected = next(
        (opt for opt in options if preferred_courier and preferred_courier in (opt.get("courier_name") or "").lower()),
        options[0],
    )
    return await _paced(
        lambda: book(
            factory,
            actor,
            quote_res["id"],
            schemas.Book(
                client_id=uuid4(),
                acknowledged=True,
                option_id=selected["option_id"],
                expected_wallet_debit_minor=selected["wallet_debit_minor"],
                order_id=order_id,
            ),
            config,
            adapter=adapter,
        )
    )
