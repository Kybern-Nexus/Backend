"""Buyer delivery quotes: frozen real parcels, server selection, one visible fee."""

import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import timedelta
from uuid import uuid4, uuid5
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

_SHIPBUBBLE_MEM_CACHE: dict[str, tuple[float, object]] = {}
_CATEGORIES_TTL_SECONDS = 6 * 3600
_ORIGIN_TTL_SECONDS = 24 * 3600
_RATES_TTL_SECONDS = 15 * 60


def _cache_get(config, key: str):
    now = time.monotonic()
    entry = _SHIPBUBBLE_MEM_CACHE.get(key)
    if entry and entry[0] > now:
        return entry[1]
    redis_url = getattr(config, "REDIS_URL", None)
    raw_url = redis_url.get_secret_value() if hasattr(redis_url, "get_secret_value") else redis_url
    if raw_url:
        try:
            import redis

            client = redis.Redis.from_url(str(raw_url), socket_connect_timeout=1, socket_timeout=1)
            raw = client.get(key)
            client.close()
            if raw:
                val = json.loads(raw)
                _SHIPBUBBLE_MEM_CACHE[key] = (now + 300, val)
                return val
        except Exception as exc:
            logger.debug("Shipbubble cache read skipped: %s", exc)
    return None


def _cache_set(config, key: str, value, ttl: int) -> None:
    _SHIPBUBBLE_MEM_CACHE[key] = (time.monotonic() + ttl, value)
    redis_url = getattr(config, "REDIS_URL", None)
    raw_url = redis_url.get_secret_value() if hasattr(redis_url, "get_secret_value") else redis_url
    if raw_url:
        try:
            import redis

            client = redis.Redis.from_url(str(raw_url), socket_connect_timeout=1, socket_timeout=1)
            client.setex(key, ttl, json.dumps(value))
            client.close()
        except Exception as exc:
            logger.debug("Shipbubble cache write skipped: %s", exc)

from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.fulfilment import view as fulfilment_view
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User

from . import crypto, local_partners, packing, service
from .models import ShippingOperation as Operation


class _LocalPrimary(Exception):
    """Internal signal: a primary-routed local partner serves this route; skip Shipbubble."""


def hours(estimate):
    text = estimate.casefold()
    numbers = {
        "one": "1",
        "two": "2",
        "three": "3",
        "four": "4",
        "five": "5",
        "six": "6",
        "seven": "7",
        "eight": "8",
        "nine": "9",
        "ten": "10",
    }
    text = re.sub(
        r"\b(" + "|".join(numbers) + r")\b", lambda match: numbers[match[0]], text
    )
    if "same day" in text or "today" in text:
        return 24
    match = re.search(
        r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\s*(?:(?:business|working)\s*)?(hours?|days?)",
        text,
    )
    if match:
        return int(match[2] or match[1]) * (24 if match[3].startswith("day") else 1)
    return None


def select_rate(options, config):
    if not options:
        service.reject("No courier currently serves this parcel and address", 422)
    known = [hours(o["delivery_estimate"]) for o in options]
    # Unknown timing is ranked after known estimates, never invented as 72 hours.
    fallback = max((t for t in known if t is not None), default=0) + 24
    times = [t if t is not None else fallback for t in known]
    prices = [o["customer_rate_minor"] for o in options]

    def norm(value, values):
        return (
            (value - min(values)) / (max(values) - min(values))
            if max(values) != min(values)
            else 0
        )

    weight = config.SHIPPING_SELECTION_PRICE_WEIGHT
    index = min(
        range(len(options)),
        key=lambda i: (
            weight * norm(prices[i], prices) + (1 - weight) * norm(times[i], times),
            prices[i],
            times[i],
            options[i]["option_id"],
        ),
    )
    return options[index], index


async def call(factory, config, function):
    """Share the provider budget with merchant preparation/booking, including reads."""
    for attempt in range(4):
        try:
            with factory.begin() as db:
                lease = service.reserve(db, config)
            break
        except HTTPException as exc:
            if exc.status_code != 429 or attempt == 3:
                raise
            await asyncio.sleep(config.SHIPPING_API_MIN_INTERVAL_SECONDS + 0.1)
    cooldown = 0
    try:
        return await function()
    except service.ShippingUnavailable as exc:
        cooldown = exc.retry_after
        raise
    finally:
        service.release(factory, config, lease, cooldown)


def _address_candidates(address) -> list[str]:
    """Build ordered geocodable address candidates while preserving state/city accuracy."""
    import re

    line = " ".join(str(address.get("line") or "").split())
    city = " ".join(str(address.get("city") or "").split())
    state = " ".join(str(address.get("state") or "").split())
    candidates: list[str] = []

    def add(value: str) -> None:
        if value and value not in candidates:
            candidates.append(value)

    add(f"{line}, {city}, {state}, Nigeria")

    # Strip descriptive Nigerian unit/landmark prefixes (e.g. "Shop 2 complex opposite ...")
    cleaned = re.sub(
        r"^(?:shop|suite|flat|room|block|plot|house|no\.?)\s*[a-z0-9/-]*[\s,.-]*(?:the\s+complex\s+)?",
        "",
        line,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^(?:opposite|opp\.?|beside|near|behind|by|after|before)\s+",
        "",
        cleaned.strip(),
        flags=re.IGNORECASE,
    ).strip(" ,.-")
    if cleaned and len(cleaned) >= 4 and cleaned.casefold() != line.casefold():
        add(f"{cleaned}, {city}, {state}, Nigeria")

    if city and state:
        add(f"{city}, {state}, Nigeria")
    return candidates


def address_payload(address, email, *, address_text: str | None = None):
    return {
        "name": address["recipient"],
        "email": email,
        "phone": service.phone(address["phone"]),
        "address": address_text
        or f"{address['line']}, {address['city']}, {address['state']}, Nigeria",
    }


async def validate_address_resilient(factory, config, api, address, email):
    """Try full street address first; fall back to cleaned/city-state if geocoder rejects."""
    candidates = _address_candidates(address)
    last_exc = None
    for idx, text in enumerate(candidates):
        payload = address_payload(address, email, address_text=text)
        try:
            raw = await call(factory, config, lambda p=payload: api.validate_address(p))
        except Exception as exc:
            # Never retry on rate-limit 429 or internal 5xx/network timeout if last candidate
            if isinstance(exc, HTTPException) and exc.status_code == 429:
                raise
            last_exc = exc
            if idx < len(candidates) - 1 and (
                isinstance(exc, (ValueError, KeyError, TypeError))
                or (isinstance(exc, HTTPException) and exc.status_code in {400, 404, 422})
                or exc.__class__.__name__ in {"ShippingRejected", "ProviderRejected"}
            ):
                continue
            raise
        if address_matches(raw, address, config):
            return raw
        if idx == len(candidates) - 1:
            return raw
    if last_exc is not None:
        raise last_exc
    service.reject("Unable to validate delivery address", 422)


def address_matches(raw, submitted, config):
    def state(value):
        value = " ".join(str(value).casefold().split())
        return (
            "fct"
            if value
            in {"abuja", "fct", "federal capital territory", "abuja fct", "fct abuja"}
            else value
        )

    return (
        type(raw.get("provider_reference")) is int
        and raw["provider_reference"] > 0
        and raw.get("country") == "NG"
        and service.allowed(raw.get("city", ""), raw.get("state", ""), config)
        and state(raw.get("state")) == state(submitted["state"])
    )


def _is_intra_ondo(origin_addr: dict, dest_addr: dict) -> tuple[bool, bool]:
    orig_state = str(origin_addr.get("state") or "").strip().casefold()
    dest_state = str(dest_addr.get("state") or "").strip().casefold()
    if orig_state != "ondo" or dest_state != "ondo":
        return False, False
    orig_city = str(origin_addr.get("city") or "").strip().casefold()
    dest_city = str(dest_addr.get("city") or "").strip().casefold()
    return True, ("akure" in orig_city and "akure" in dest_city)


def _ondo_fallback_option(ident, index: int, within_akure: bool) -> dict:
    fee_minor = (150000 if within_akure else 250000) if index == 0 else 0
    return {
        "option_id": str(uuid5(ident, f"ondo-local-{index}")),
        "courier_name": "Ondo Local Dispatch",
        "service_type": "pickup",
        "customer_rate_minor": fee_minor,
        "wallet_debit_minor": fee_minor,
        "currency": "NGN",
        "delivery_estimate": "Same day – 24 hours" if within_akure else "1 – 2 days",
        "pickup_estimate": "Within 24 hours",
    }


async def rates(factory, actor, body, config, *, adapter=None):
    service.configure(config)
    with factory.begin() as db:
        user = db.get(User, actor)
        store = db.get(Store, body.store_id)
        if (
            not user
            or not user.is_active
            or not user.email_verified
            or user.deleted_at is not None
        ):
            service.reject(
                "Sign in with an active verified account to calculate delivery", 403
            )
        if (
            not store
            or store.deleted_at is not None
            or store.store_status != StoreStatus.ACTIVE
        ):
            service.reject("Store unavailable", 404)
        if not fulfilment_view(db, store)["terms"]["delivery"]["enabled"]:
            service.reject("Delivery is not enabled for this store")
        frozen = packing.plan(db, actor, store.id, item_keys=body.item_keys)
        command = body.model_dump(mode="json")
        if command.get("item_keys") is None:
            command.pop("item_keys", None)
        digest = hashlib.sha256(
            service.encoded({"command": command, "packing": frozen}).encode()
        ).hexdigest()
        old = db.scalar(
            select(Operation).where(
                Operation.actor_id == actor, Operation.client_id == body.client_id
            )
        )
        if old:
            if old.digest != digest:
                service.reject(
                    "This delivery request belongs to a different basket or address. Request fresh rates"
                )
            return service.view(old, config)
        merchant = db.get(User, store.owner_id)
        origin_email = merchant.email
        destination_email = user.email
        row = Operation(
            id=uuid4(),
            actor_id=actor,
            store_id=store.id,
            client_id=body.client_id,
            kind="quote",
            environment=service.provider_environment(config),
            scope=service.scope(config),
            digest=digest,
            state="submitting",
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(seconds=config.SHIPPING_QUOTE_TTL_SECONDS),
        )
        row.encrypted_request = crypto.seal(
            service.encoded({"command": command, "packing": frozen}),
            service.aad(row, "request"),
            config,
        )
        db.add(row)
        ident = row.id
    api = adapter or service.adapter_for(config)
    use_cache = adapter is None
    scope_key = service.scope(config)
    intra_ondo, within_akure = _is_intra_ondo(frozen["origin"], command["address"])
    allow_ondo_fallback = (
        use_cache
        and intra_ondo
        and getattr(config, "ONDO_LOCAL_FALLBACK_ENABLED", True)
    )
    local_options: dict[int, dict] = {}
    local_primary = False
    if use_cache:
        with factory() as partner_db:
            partner_row = local_partners.find_matching_partner(
                partner_db, frozen["origin"], command["address"]
            )
            if partner_row is not None:
                local_primary = partner_row.routing_mode == "primary"
                for n in range(len(frozen["parcels"])):
                    quoted = local_partners.quote_for_route(
                        partner_db,
                        frozen["origin"],
                        command["address"],
                        ident,
                        n,
                        partner=partner_row,
                    )
                    if quoted:
                        local_options[n] = quoted[1]
                if len(local_options) != len(frozen["parcels"]):
                    local_options, local_primary = {}, False
    state, response = "unknown", None
    try:
        origin = None
        destination = None
        skip_provider_rates = False
        try:
            if local_primary:
                raise _LocalPrimary()
            cat_cache_key = f"shipbubble:categories:{scope_key}"
            cats = _cache_get(config, cat_cache_key) if use_cache else None
            if cats is None:
                cats = await call(factory, config, api.categories)
                if use_cache and isinstance(cats, list) and cats:
                    _cache_set(config, cat_cache_key, cats, _CATEGORIES_TTL_SECONDS)
            supported = {c["id"] for c in cats}
            if any(p["category_id"] not in supported for p in frozen["parcels"]):
                service.reject(
                    "The merchant needs to update an unsupported shipping category", 422
                )
            origin_digest = hashlib.sha256(
                service.encoded({"origin": frozen["origin"], "email": origin_email}).encode()
            ).hexdigest()
            origin_cache_key = f"shipbubble:origin:{scope_key}:{origin_digest}"
            origin = _cache_get(config, origin_cache_key) if use_cache else None
            if origin is None:
                origin = await validate_address_resilient(
                    factory, config, api, frozen["origin"], origin_email
                )
                if use_cache and address_matches(origin, frozen["origin"], config):
                    _cache_set(config, origin_cache_key, origin, _ORIGIN_TTL_SECONDS)
            destination = await validate_address_resilient(
                factory, config, api, command["address"], destination_email
            )
            for raw, submitted in (
                (origin, frozen["origin"]),
                (destination, command["address"]),
            ):
                if not address_matches(raw, submitted, config):
                    service.reject(
                        "The validated delivery location does not match the supplied state or coverage. Check the address before checkout",
                        422,
                    )
        except Exception as prep_exc:
            if (allow_ondo_fallback or isinstance(prep_exc, _LocalPrimary)) and not (
                isinstance(prep_exc, HTTPException) and prep_exc.status_code == 429
            ):
                logger.warning(
                    "shipping.ondo_fallback.prep exc=%s: %s",
                    type(prep_exc).__name__,
                    prep_exc,
                )
                origin = {
                    "provider_reference": 0,
                    "city": frozen["origin"].get("city", "Akure"),
                    "state": "Ondo",
                    "country": "NG",
                }
                destination = {
                    "provider_reference": 0,
                    "city": command["address"].get("city", "Akure"),
                    "state": "Ondo",
                    "country": "NG",
                }
                skip_provider_rates = True
            else:
                raise
        pickup = (
            utcnow().astimezone(ZoneInfo(config.SHIPPING_TIMEZONE)).date()
            + timedelta(days=1)
        ).isoformat()
        parcels = []
        for i, parcel in enumerate(frozen["parcels"]):
            request = {
                **{
                    k: parcel[k]
                    for k in ("category_id", "package_items", "dimensions_cm")
                },
                "origin_reference": origin["provider_reference"],
                "destination_reference": destination["provider_reference"],
                "pickup_date": pickup,
                "service_type": "pickup",
            }
            if skip_provider_rates:
                raw = {"fallback": "ondo_local"}
                public = {"options": [local_options.get(i) or _ondo_fallback_option(ident, i, within_akure)]}
            else:
                rate_key = None
                raw = None
                if use_cache:
                    total_wt = sum(
                        float(item.get("unit_weight") or 0)
                        * float(item.get("quantity") or 1)
                        for item in (parcel.get("package_items") or [])
                    )
                    rate_digest = hashlib.sha256(
                        service.encoded(
                            {
                                "origin_reference": origin["provider_reference"],
                                "destination_reference": destination["provider_reference"],
                                "category_id": parcel["category_id"],
                                "dimensions_cm": parcel["dimensions_cm"],
                                "weight_tier": round(total_wt * 2) / 2,
                                "pickup_date": pickup,
                            }
                        ).encode()
                    ).hexdigest()
                    rate_key = f"shipbubble:rates:{scope_key}:{rate_digest}"
                    raw = _cache_get(config, rate_key)
                if raw is None:
                    try:
                        raw = await call(
                            factory, config, lambda request=request: api.rates(request)
                        )
                        if use_cache and rate_key and isinstance(raw, dict):
                            _cache_set(config, rate_key, raw, _RATES_TTL_SECONDS)
                    except Exception as rate_exc:
                        if allow_ondo_fallback:
                            logger.warning(
                                "shipping.ondo_fallback.rates exc=%s: %s",
                                type(rate_exc).__name__,
                                rate_exc,
                            )
                            raw = {"fallback": "ondo_local"}
                            public = {
                                "options": [local_options.get(i) or _ondo_fallback_option(ident, i, within_akure)]
                            }
                        else:
                            raise
                if raw != {"fallback": "ondo_local"}:
                    public, _ = service.normalize_rates(
                        raw, uuid5(ident, str(i)), "pickup"
                    )
                    if not public["options"] and allow_ondo_fallback:
                        raw = {"fallback": "ondo_local"}
                        public["options"] = [local_options.get(i) or _ondo_fallback_option(ident, i, within_akure)]
            selected, index = select_rate(public["options"], config)
            parcels.append(
                {
                    "request": request,
                    "raw": raw,
                    "selected": selected,
                    "selected_index": index,
                }
            )
        option = {
            "option_id": str(uuid5(ident, "delivery")),
            "courier_name": "MartsPlaza delivery",
            "service_type": "pickup",
            "customer_rate_minor": sum(
                p["selected"]["customer_rate_minor"] for p in parcels
            ),
            "wallet_debit_minor": sum(
                p["selected"]["wallet_debit_minor"] for p in parcels
            ),
            "currency": "NGN",
            "delivery_estimate": " · ".join(
                dict.fromkeys(p["selected"]["delivery_estimate"] for p in parcels)
            ),
            "pickup_estimate": " · ".join(
                dict.fromkeys(p["selected"]["pickup_estimate"] for p in parcels)
            ),
        }
        if (
            max(option["customer_rate_minor"], option["wallet_debit_minor"])
            > 9007199254740991
        ):
            service.reject(
                "The basket’s delivery total exceeds the supported amount", 422
            )
        if option["customer_rate_minor"] < option["wallet_debit_minor"]:
            service.reject(
                "Delivery pricing needs an internal review before checkout", 409
            )
        response = {
            "parcels": parcels,
            "origin": origin,
            "destination": destination,
            "public": {
                "options": [option],
                "selected_option": option,
                "parcel_count": len(parcels),
                "checkout_usable": True,
                "environment": service.provider_environment(config),
            },
        }
        state = "complete"
    except HTTPException:
        with factory.begin() as db:
            row = db.get(Operation, ident, with_for_update=True)
            row.state = "rejected"
        raise
    except (ValueError, TypeError, KeyError):
        state = "review"
    except Exception as exc:  # noqa: BLE001 -- persist ambiguous upstream outcomes
        logger.warning("shipping.quote.unknown exc=%s: %s", type(exc).__name__, exc)
        state = "unknown"
    finally:
        if adapter is None:
            await api.close()
    with factory.begin() as db:
        row = db.get(Operation, ident, with_for_update=True)
        row.state = state
        if response is not None:
            row.encrypted_response = crypto.seal(
                service.encoded(response), service.aad(row, "response"), config
            )
        return service.view(row, config)


def validate_snapshot(db, op, choice, config, *, selection=None):
    saved = json.loads(
        crypto.open_text(op.encrypted_request, service.aad(op, "request"), config)
    )
    if saved.get("packing") != packing.plan(
        db, op.actor_id, op.store_id, selection=selection
    ):
        service.reject(
            "Your basket or shipping details changed. Calculate delivery again"
        )
    def _norm_address(addr):
        return {k: v for k, v in addr.items() if v is not None}

    if (
        not choice.address
        or _norm_address(choice.address.model_dump(mode="json"))
        != _norm_address(saved["command"]["address"])
    ):
        service.reject("The delivery address changed. Calculate delivery again")
    return saved["packing"]


def select_paid_rates(candidate_sets, budget_minor, config):
    """Choose weighted feasible services while reserving each later parcel's minimum."""
    if any(not options for options in candidate_sets):
        return None
    minima = [
        min(o["wallet_debit_minor"] for o in options) for options in candidate_sets
    ]
    if sum(minima) > budget_minor:
        return None
    remaining, reserved = budget_minor, sum(minima)
    selections = []
    for options, minimum in zip(candidate_sets, minima, strict=True):
        reserved -= minimum
        affordable = [
            o for o in options if o["wallet_debit_minor"] <= remaining - reserved
        ]
        selected, _ = select_rate(affordable, config)
        selections.append(selected)
        remaining -= selected["wallet_debit_minor"]
    return selections
