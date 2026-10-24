"""Merchant authority, public fulfilment facts and checkout-time validation."""

from typing import get_args
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from api.modules.catalog.service import owned_store
from api.infrastructure.identity.sessions import eligible
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .models import FulfilmentSettings
from . import fulfilment_schemas as schema
from .service import reject


def defaults():
    return schema.Terms().model_dump(mode="json")


def view(db, store, *, lock=False):
    query = select(FulfilmentSettings).where(FulfilmentSettings.store_id == store.id)
    if lock:
        query = query.with_for_update(read=True).execution_options(
            populate_existing=True
        )
    row = db.scalar(query)
    return {
        "store_name": store.store_name,
        "revision": row.revision if row else 0,
        "terms": row.config if row else defaults(),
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
    value = body.model_dump(mode="json", exclude={"expected_revision"})
    if row.config == value:
        return view(db, store)
    if row.revision != body.expected_revision:
        reject("Your fulfilment settings changed. Refresh before saving.")
    row.config = value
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


def snapshot(db, store, choice):
    if choice is None:
        return {"status": "unresolved", "method": None, "fee_minor": None}
    data = view(db, store, lock=True)
    if choice.expected_settings_revision != data["revision"]:
        reject("Fulfilment options changed. Review this store’s current options.")
    terms = data["terms"][choice.method]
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
