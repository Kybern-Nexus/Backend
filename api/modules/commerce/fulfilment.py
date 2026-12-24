"""Merchant authority, public fulfilment facts and checkout-time validation."""

from typing import get_args
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from api.modules.catalog.service import owned_store
from api.infrastructure.identity.sessions import eligible
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .models import FulfilmentSettings, CheckoutReview
from . import fulfilment_schemas as schema
from .service import reject


def defaults():
    return schema.Terms().model_dump(mode="json")


def store_defaults(store=None):
    """Store creation is not confirmation of delivery or physical pickup.

    Address text and opening hours cannot establish a collection arrangement,
    free pickup, promised preparation time or nationwide courier coverage.
    """
    return defaults()


def view(db, store, *, lock=False):
    query = select(FulfilmentSettings).where(FulfilmentSettings.store_id == store.id)
    if lock:
        query = query.with_for_update(read=True).execution_options(
            populate_existing=True
        )
    row = db.scalar(query)
    return {
        "store_name": store.store_name,
        "business_hours": store.business_hours,
        "hours_timezone": "Africa/Lagos",
        "revision": row.revision if row else 0,
        "terms": row.config if row and row.revision > 0 else defaults(),
        "states": list(get_args(schema.State)),
    }


def merchant_store(db, user):
    actor = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if not actor or not eligible(actor):
        reject("Merchant account unavailable", 403)
    return owned_store(db, actor)


def read_merchant(db, user):
    return view(db, merchant_store(db, user))


def update(db, user, body):
    store = merchant_store(db, user)
    store = db.scalar(
        select(Store)
        .where(Store.id == store.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    db.execute(
        insert(FulfilmentSettings)
        .values(store_id=store.id, revision=0, config=defaults())
        .on_conflict_do_nothing()
    )
    row = db.scalar(
        select(FulfilmentSettings)
        .where(FulfilmentSettings.store_id == store.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    value = body.model_dump(
        mode="json",
        exclude={"expected_revision", "business_hours", "expected_business_hours"},
    )
    opening = (
        body.business_hours if body.business_hours is not None else store.business_hours
    )
    if (
        body.business_hours is not None
        and store.business_hours
        and store.business_hours != opening
        and body.expected_business_hours != store.business_hours
    ):
        reject("Physical opening hours changed. Refresh before saving.")
    from .pickup_hours import configured

    if body.pickup.enabled and not configured(opening):
        reject("Set at least one physical opening period before enabling pickup.")
    if row.revision > 0 and row.config == value and store.business_hours == opening:
        return view(db, store)
    if row.revision != body.expected_revision:
        reject("Your fulfilment settings changed. Refresh before saving.")
    row.config = value
    store.business_hours = opening
    row.revision += 1
    db.flush()
    return view(db, store)


def public(db, ident):
    store = db.scalar(
        select(Store).where(
            Store.id == ident,
            Store.deleted_at.is_(None),
            Store.store_status == StoreStatus.ACTIVE,
        )
    )
    if not store:
        reject("Store unavailable", 404)
    data = view(db, store)
    empty = defaults()
    data["terms"] = {
        kind: value if value["enabled"] else empty[kind]
        for kind, value in data["terms"].items()
    }
    return {**data, "accepting_orders": store.accepting_orders}


def snapshot(db, store, choice, *, buyer_id=None, selection=None):
    if choice is None:
        return {"status": "unresolved", "method": None, "fee_minor": None}
    data = view(db, store, lock=True)
    if choice.expected_settings_revision != data["revision"]:
        reject("Fulfilment options changed. Review this store’s current options.")
    terms = data["terms"][choice.method]
    if choice.method == "delivery" and choice.shipping_quote_id is not None:
        from api.infrastructure.jobs.models import utcnow
        from api.modules.shipping import crypto as ship_crypto, service as ship_service
        from api.modules.shipping.models import ShippingOperation
        from api.v1.utils.config import settings
        import json

        if not settings.SHIPPING_ENABLED or buyer_id is None:
            reject("Live shipping quotes are unavailable.")
        op = db.get(ShippingOperation, choice.shipping_quote_id)
        if (
            not op
            or op.actor_id != buyer_id
            or op.store_id != store.id
            or op.kind != "quote"
            or op.state != "complete"
            or op.scope != ship_service.scope(settings)
            or op.expires_at <= utcnow()
        ):
            reject(
                "This shipping quote expired or is unavailable. Request fresh rates."
            )
        from api.modules.shipping.checkout_quotes import validate_snapshot

        validate_snapshot(db, op, choice, settings, selection=selection)
        if not terms["enabled"]:
            reject("Delivery is no longer available for this store")
        decrypted = json.loads(
            ship_crypto.open_text(
                op.encrypted_response, ship_service.aad(op, "response"), settings
            )
        )
        options = decrypted.get("public", {}).get("options", [])
        option = next(
            (
                o
                for o in options
                if o.get("option_id") == str(choice.shipping_option_id)
            ),
            None,
        )
        if not option:
            reject("The selected courier option is unavailable. Request fresh rates.")
        quoted_fee = option["customer_rate_minor"]
        if quoted_fee != choice.expected_fee_minor:
            reject("The shipping rate changed. Review the current courier rate.")
        terms = {
            **terms,
            "fee_minor": quoted_fee,
            "dispatch_within_days": terms.get("dispatch_within_days") or 7,
            "delivery_fee_locked_on_payment": True,
            "shipping_quote_id": str(op.id),
            "shipping_option_id": str(choice.shipping_option_id),
            "courier_name": option.get("courier_name"),
            "delivery_estimate": option.get("delivery_estimate"),
        }
        return {
            "method": choice.method,
            "settings_revision": data["revision"],
            "status": "confirmed",
            "fee_minor": quoted_fee,
            "dispatch_within_days": terms.get("dispatch_within_days") or 7,
            "delivery_fee_locked_on_payment": True,
            "terms": terms,
            "address": choice.address.model_dump(mode="json")
            if choice.address
            else None,
        }
    if choice.method == "delivery":
        reject(
            "Calculate a MartsPlaza delivery fee before checkout. Merchant delivery is not available yet."
        )
    if not terms["enabled"]:
        reject("This fulfilment option is unavailable.")
    if terms["fee_minor"] != choice.expected_fee_minor:
        reject("The fulfilment fee changed. Review the current fee.")
    if choice.method == "delivery":
        if (
            terms["coverage"] == "states"
            and choice.address.state not in terms["states"]
        ):
            reject("This store does not deliver to the selected state.")
        timing_known = (
            terms["dispatch_within_days"] is not None
            and terms["estimated_min_days"] is not None
        )
    else:
        from .pickup_hours import configured

        if not configured(store.business_hours):
            reject(
                "Pickup needs the store’s listed physical opening hours. Choose delivery or ask the merchant to set their hours."
            )
        terms = {
            **terms,
            "business_hours": store.business_hours,
            "hours_timezone": "Africa/Lagos",
            "pickup_hours_policy": "listed-hours-v1",
        }
        timing_known = terms["ready_within_days"] is not None
    return {
        "method": choice.method,
        "settings_revision": data["revision"],
        "status": "confirmed"
        if terms["fee_minor"] is not None and timing_known
        else "requires_confirmation",
        "fee_minor": terms["fee_minor"],
        "terms": terms,
        "address": choice.address.model_dump(mode="json") if choice.address else None,
    }


def _saved_address_redis_key(user_id) -> str:
    return f"martsplaza:saved-address:{user_id}"


def save_address(user, body):
    import json
    import logging
    from api.v1.utils.config import settings

    data = body.model_dump(mode="json")
    redis_url = getattr(settings, "REDIS_URL", None)
    raw_url = redis_url.get_secret_value() if hasattr(redis_url, "get_secret_value") else redis_url
    if raw_url:
        try:
            import redis

            client = redis.Redis.from_url(str(raw_url), socket_connect_timeout=1, socket_timeout=1)
            client.setex(_saved_address_redis_key(user.id), 365 * 24 * 3600, json.dumps(data))
            client.close()
        except Exception as exc:
            logging.getLogger(__name__).debug("Saved address Redis write skipped: %s", exc)
    return {"address": data}


def saved_address(db, user):
    import json
    import logging
    from api.v1.utils.config import settings

    redis_url = getattr(settings, "REDIS_URL", None)
    raw_url = redis_url.get_secret_value() if hasattr(redis_url, "get_secret_value") else redis_url
    if raw_url:
        try:
            import redis

            client = redis.Redis.from_url(str(raw_url), socket_connect_timeout=1, socket_timeout=1)
            raw = client.get(_saved_address_redis_key(user.id))
            client.close()
            if raw:
                addr = json.loads(raw)
                if isinstance(addr, dict) and addr.get("line") and addr.get("city") and addr.get("state"):
                    return {"address": addr}
        except Exception as exc:
            logging.getLogger(__name__).debug("Saved address Redis read skipped: %s", exc)
    rows = db.scalars(
        select(CheckoutReview)
        .where(CheckoutReview.buyer_id == user.id)
        .order_by(CheckoutReview.created_at.desc())
        .limit(10)
    ).all()
    for row in rows:
        fulfilment_req = (row.request or {}).get("fulfilment")
        if (
            not isinstance(fulfilment_req, dict)
            or fulfilment_req.get("method") != "delivery"
        ):
            continue
        addr = fulfilment_req.get("address")
        if not isinstance(addr, dict):
            continue
        recipient = str(addr.get("recipient") or "").strip()
        phone = str(addr.get("phone") or "").strip()
        line = str(addr.get("line") or "").strip()
        city = str(addr.get("city") or "").strip()
        state = str(addr.get("state") or "").strip()
        if recipient and phone and line and city and state:
            return {
                "address": {
                    "recipient": recipient,
                    "phone": phone,
                    "line": line,
                    "city": city,
                    "state": state,
                    "country": "NG",
                }
            }
    return {"address": None}
