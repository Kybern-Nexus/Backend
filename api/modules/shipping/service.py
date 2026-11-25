"""Owned encrypted shipping preparations; quotes never authorize checkout or dispatch."""

import hashlib
import json
from datetime import timedelta
from uuid import uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.identity.http import PRIVATE
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.shipping_provider import (
    adapter_for,
    provider_environment,
    provider_scope,
    validate_provider,
)
from api.infrastructure.telemetry import observed_async
from api.modules.commerce.fulfilment import merchant_store
from api.v1.app.user.models.user_model import User

from . import crypto
from .models import ShippingBudget as Budget
from .models import ShippingOperation as Operation
from .provider import ShippingUnavailable


class OutsideCoverage(ValueError):
    pass


def reject(message, code=409):
    raise HTTPException(code, message, headers=PRIVATE)


def configure(config):
    if not config.SHIPPING_ENABLED:
        raise ValueError("Shipping is disabled")
    validate_provider(config)
    crypto.keys(config)


def scope(config):
    return provider_scope(config)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def aad(row, kind):
    return f"shipping:v1:{row.id}:{row.actor_id}:{row.store_id}:{row.scope}:{row.digest}:{kind}"


def owner(db, actor):
    user = db.get(User, actor)
    if not user:
        reject("Merchant account unavailable", 403)
    return user, merchant_store(db, user)


def reserve(db, config, now=None):
    now = now or utcnow()
    key = scope(config)
    db.execute(insert(Budget).values(scope=key, next_at=now).on_conflict_do_nothing())
    row = db.get(Budget, key, with_for_update=True, populate_existing=True)
    if row.next_at > now or row.lease_until and row.lease_until > now:
        reject("Shipping checks are busy. Wait a few seconds before continuing", 429)
    row.lease_id = uuid4()
    row.lease_until = now + timedelta(seconds=config.SHIPPING_TIMEOUT_SECONDS + 10)
    row.next_at = now + timedelta(seconds=config.SHIPPING_API_MIN_INTERVAL_SECONDS)
    return row.lease_id


def release(factory, config, lease, retry_after=0):
    with factory.begin() as db:
        row = db.get(Budget, scope(config), with_for_update=True)
        if row and row.lease_id == lease:
            row.lease_id = row.lease_until = None
            row.next_at = max(row.next_at, utcnow() + timedelta(seconds=retry_after))


def text(value, limit):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Invalid shipping response")
    return value.strip()


def phone(value):
    value = str(value)
    return "+234" + value[1:] if value.startswith("0") else value


def allowed(city, state, config):
    # Both the owner's wildcard configuration and empty defaults are nationwide.
    cities = {x.strip().casefold() for x in config.SHIPPING_ALLOWED_CITIES}
    states = {x.strip().casefold() for x in config.SHIPPING_ALLOWED_STATES}
    return (
        bool(city.strip() and state.strip())
        and (not cities or "*" in cities or city.strip().casefold() in cities)
        and (not states or "*" in states or state.strip().casefold() in states)
    )


def normalize_address(data, command, config):
    if (
        not isinstance(data, dict)
        or type(data.get("provider_reference")) is not int
        or data["provider_reference"] <= 0
    ):
        raise ValueError("Invalid shipping address")
    if data.get("country") != "NG" or not allowed(
        text(data.get("city"), 100), text(data.get("state"), 100), config
    ):
        raise OutsideCoverage(
            "Validated address is outside configured delivery restrictions"
        )
    return {
        "purpose": command.purpose,
        "label": command.label,
        "formatted_address": text(data.get("formatted_address"), 500),
        "city": data["city"],
        "state": data["state"],
        "country": "NG",
        "sandbox_only": True,
        "live_serviceability_verified": False,
    }


def normalize_rates(data, ident, service_type):
    token = text(data.get("token"), 256)
    values = data.get("options")
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("Invalid courier list")
    options = []
    for index, item in enumerate(values):
        if (
            not isinstance(item, dict)
            or item.get("currency") != "NGN"
            or item.get("service_type") != service_type
        ):
            raise ValueError("Unexpected courier service or currency")
        reference = text(item.get("provider_reference"), 220)
        for field in ["customer_rate_minor", "wallet_debit_minor", "vat_minor"]:
            if (
                type(item.get(field)) is not int
                or not 0 <= item[field] <= 9007199254740991
            ):
                raise ValueError("Exact integer shipping price required")
        options.append(
            {
                "option_id": str(uuid5(ident, f"{index}:{reference}")),
                "courier_name": text(item.get("courier_name"), 120),
                "service_type": service_type,
                **{
                    field: item[field]
                    for field in [
                        "customer_rate_minor",
                        "wallet_debit_minor",
                        "vat_minor",
                    ]
                },
                "currency": "NGN",
                "pickup_estimate": text(item.get("pickup_estimate"), 200),
                "delivery_estimate": text(item.get("delivery_estimate"), 200),
                "station_address": text(item["station_address"], 500)
                if service_type == "dropoff" and item.get("station_address") is not None
                else None,
                "booking_available": False,
            }
        )
    return {
        "options": options,
        "sandbox_only": True,
        "checkout_usable": False,
        "booking_available": False,
        "live_serviceability_verified": False,
    }, token


def view(row, config):
    value = {
        "id": str(row.id),
        "kind": row.kind,
        "state": row.state,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "expired": row.expires_at <= utcnow(),
        "environment": row.environment,
        "sandbox_only": row.environment == "sandbox",
        "booking_available": bool(
            config.SHIPPING_BOOKING_ENABLED
            and row.kind == "quote"
            and row.state == "complete"
            and row.expires_at > utcnow()
            and row.scope == scope(config)
        ),
    }
    original = json.loads(
        crypto.open_text(row.encrypted_request, aad(row, "request"), config)
    )
    command = original.get("command", {})
    if original.get("packing") is not None:
        value["booking_available"] = False  # Buyer quotes bind orders; only paid merchant parcels can book.
    value["label"] = command.get("label", "Package quote")
    if row.state == "complete":
        value["result"] = json.loads(
            crypto.open_text(row.encrypted_response, aad(row, "response"), config)
        )["public"]
        value["result"]["booking_available"] = value["booking_available"]
        for option in value["result"].get("options", []):
            option["booking_available"] = value["booking_available"]
    elif row.state in {"unknown", "submitting"}:
        value["message"] = (
            "The provider result needs confirmation. This command will not be automatically resubmitted."
        )
    else:
        value["message"] = (
            "The provider response could not be accepted. Check the address or package details before making a new request."
        )
    if row.state == "review" and row.encrypted_response:
        evidence = json.loads(
            crypto.open_text(row.encrypted_response, aad(row, "response"), config)
        )
        if evidence.get("reason") == "outside_coverage":
            value["message"] = (
                "The provider validated a location outside the configured delivery restrictions. Choose another address; this result cannot be used for a quote."
            )
    return value


def owned(db, actor, ident, config, *, kind=None, active=False):
    _, store = owner(db, actor)
    row = db.scalar(
        select(Operation).where(
            Operation.id == ident,
            Operation.actor_id == actor,
            Operation.store_id == store.id,
        )
    )
    if not row or kind and row.kind != kind:
        reject("Shipping preparation unavailable", 404)
    if active and (
        row.state != "complete"
        or row.expires_at <= utcnow()
        or row.scope != scope(config)
    ):
        reject("Validate current addresses before requesting rates")
    return row


@observed_async("shipping.categories")
async def categories(factory, actor, config, *, adapter=None):
    configure(config)
    with factory.begin() as db:
        owner(db, actor)
        row = db.get(Budget, scope(config))
        if row and row.categories_until and row.categories_until > utcnow():
            return row.categories
        lease = reserve(db, config)
    api = adapter or adapter_for(config)
    cooldown = 0
    try:
        raw = await api.categories()
        if not isinstance(raw, list) or len(raw) > 200:
            raise ValueError("Invalid categories")
        values = []
        for item in raw:
            ident = item.get("id")
            if type(ident) is not int or ident <= 0:
                raise ValueError("Invalid category")
            values.append({"id": ident, "name": text(item.get("name"), 100)})
        if len({x["id"] for x in values}) != len(values):
            raise ValueError("Duplicate categories")
        with factory.begin() as db:
            owner(db, actor)
            row = db.get(Budget, scope(config), with_for_update=True)
            row.categories = values
            row.categories_until = utcnow() + timedelta(minutes=10)
        return values
    except ShippingUnavailable as error:
        cooldown = error.retry_after
        reject("Shipping categories are temporarily unavailable", 503)
    finally:
        if adapter is None:
            await api.close()
        release(factory, config, lease, cooldown)


def quote_request(db, actor, body, config, *, require_category=True):
    today = utcnow().astimezone(ZoneInfo(config.SHIPPING_TIMEZONE))
    if not today.date() <= body.pickup_date <= today.date() + timedelta(days=7):
        reject("Choose a pickup date within the next seven days", 422)
    if today.hour >= 18 and body.pickup_date == today.date():
        reject("After 6pm, choose tomorrow or a later pickup date", 422)
    catalog = db.get(Budget, scope(config))
    if require_category and (
        not catalog
        or not catalog.categories_until
        or catalog.categories_until <= utcnow()
        or body.category_id not in {x["id"] for x in catalog.categories}
    ):
        reject("Load current shipping categories before requesting a quote")
    origin = owned(db, actor, body.origin_id, config, kind="address", active=True)
    destination = owned(
        db, actor, body.destination_id, config, kind="address", active=True
    )
    first = json.loads(
        crypto.open_text(origin.encrypted_response, aad(origin, "response"), config)
    )
    last = json.loads(
        crypto.open_text(
            destination.encrypted_response, aad(destination, "response"), config
        )
    )
    if (
        origin.id == destination.id
        or first["public"]["purpose"] != "origin"
        or last["public"]["purpose"] != "destination"
    ):
        reject("Choose a validated pickup address and a separate destination")
    for item in [first, last]:
        if not allowed(item["public"]["city"], item["public"]["state"], config):
            reject("Address is outside the configured delivery restrictions")
    return {
        "origin_reference": first["raw"]["provider_reference"],
        "destination_reference": last["raw"]["provider_reference"],
        "pickup_date": body.pickup_date.isoformat(),
        "category_id": body.category_id,
        "package_items": [x.model_dump(mode="json") for x in body.package_items],
        "dimensions_cm": body.dimensions_cm.model_dump(mode="json"),
        "service_type": body.service_type,
    }


@observed_async("shipping.prepare")
async def prepare(factory, actor, kind, body, config, *, adapter=None):
    configure(config)
    if body.acknowledged is not True:
        reject(
            "Confirm permission to share the shipping details and use validation credits",
            422,
        )
    with factory.begin() as db:
        # Acquire the actor write lock before merchant_store takes any shared locks.
        db.get(User, actor, with_for_update=True, populate_existing=True)
        user, store = owner(db, actor)
        digest = hashlib.sha256(
            encoded(
                {
                    "kind": kind,
                    "body": body.model_dump(mode="json"),
                    "profile": [user.first_name, user.last_name, user.email],
                    "scope": scope(config),
                }
            ).encode()
        ).hexdigest()
        old = db.scalar(
            select(Operation).where(
                Operation.actor_id == actor, Operation.client_id == body.client_id
            )
        )
        if old:
            if old.digest != digest or old.kind != kind or old.store_id != store.id:
                reject("This shipping command changed. Refresh the saved preparation")
            return view(old, config)
        if kind == "address":
            if not allowed(body.city, body.state, config):
                reject("Delivery is limited to the configured delivery areas", 422)
            name = " ".join(x for x in [user.first_name, user.last_name] if x)
            if not name or not user.email:
                reject("Complete your account name and email first", 422)
            request = {
                "name": name,
                "email": user.email,
                "phone": phone(body.phone),
                "address": f"{body.line}, {body.city}, {body.state}, Nigeria",
            }
            ttl = config.SHIPPING_ADDRESS_TTL_SECONDS
        elif kind == "quote":
            request = quote_request(db, actor, body, config)
            ttl = config.SHIPPING_QUOTE_TTL_SECONDS
        else:
            raise ValueError("Unknown shipping operation")
        lease = reserve(db, config)
        now = utcnow()
        row = Operation(
            id=uuid4(),
            actor_id=actor,
            store_id=store.id,
            client_id=body.client_id,
            kind=kind,
            environment=provider_environment(config),
            scope=scope(config),
            digest=digest,
            state="submitting",
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        row.encrypted_request = crypto.seal(
            encoded(
                {"provider_request": request, "command": body.model_dump(mode="json")}
            ),
            aad(row, "request"),
            config,
        )
        db.add(row)
        ident = row.id
    api = adapter or adapter_for(config)
    state = "unknown"
    response = None
    cooldown = 0
    try:
        raw = await (
            api.validate_address(request) if kind == "address" else api.rates(request)
        )
        if kind == "address":
            public = normalize_address(raw, body, config)
        else:
            public, _ = normalize_rates(raw, ident, body.service_type)
        public["environment"] = provider_environment(config)
        public["sandbox_only"] = provider_environment(config) == "sandbox"
        response = encoded({"raw": raw, "public": public})
        state = "complete"
    except ShippingUnavailable as error:
        cooldown = error.retry_after
        if error.status in {400, 401, 403, 404, 422}:
            state = "rejected"
    except OutsideCoverage:
        state = "review"
        response = encoded({"raw": raw, "public": {}, "reason": "outside_coverage"})
    except (ValueError, TypeError, KeyError, AttributeError):
        state = "review"
    except Exception:  # noqa: BLE001 -- preserve the committed POST fence
        cooldown = 30
    finally:
        if adapter is None:
            await api.close()
        release(factory, config, lease, cooldown)
    with factory.begin() as db:
        row = db.get(Operation, ident, with_for_update=True)
        row.state = state
        if response is not None:
            row.encrypted_response = crypto.seal(response, aad(row, "response"), config)
    # Retain a known response even if access changes during provider I/O.
    # The separate authorization check must never roll that evidence back.
    with factory() as db:
        return view(owned(db, actor, ident, config), config)


@observed_async("shipping.checkout_rates")
async def checkout_rates(factory, actor, body, config, *, adapter=None):
    from .checkout_quotes import rates
    return await rates(factory, actor, body, config, adapter=adapter)
