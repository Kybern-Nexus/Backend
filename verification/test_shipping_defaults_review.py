"""Only confirmed merchant origin and packing facts may produce courier parcels."""

# ruff: noqa: F401,F811
import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select

from verification.test_shipping_packing import shipping, catalog, identity, work
from verification.test_shipping_preparation import API
from api.modules.catalog import service as catalog_service, schemas as catalog_schemas
from api.modules.catalog.models import CatalogUnit
from api.modules.commerce import fulfilment, fulfilment_schemas
from api.modules.commerce import service as cart, schemas as cart_schemas
from api.modules.commerce.models import Cart, FulfilmentSettings
from api.modules.shipping import packing, schemas, service as shipping_service
from api.modules.shipping.models import ShippingStoreSettings
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.managers.store_manager import StoreManager
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.schemas.requests.store import StoreCreateRequest
from api.v1.app.user.models.user_model import User


def origin():
    return {
        "recipient": "Synthetic confirmed merchant",
        "phone": "08030000001",
        "line": "12 Lagos Road, Akure, Ondo",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }


def test_draft_defaults_do_not_guess_a_store_origin_or_physical_parcel():
    # Even the address named in review finding 6 cannot become an origin.
    assert packing.default_shipping_config(None, None) == {
        "origin": None,
        "profiles": [],
        "assignments": [],
        "default_profile_ids": [],
    }
    assert fulfilment.store_defaults() == fulfilment.defaults()
    for missing in ("city", "state"):
        value = origin()
        value.pop(missing)
        with pytest.raises(ValidationError):
            packing.Update(expected_revision=0, origin=value)
    with pytest.raises(ValidationError):
        packing.Profile.model_validate(
            {
                "id": str(uuid4()),
                "name": "A rice bag is not a generic item",
                "quantity_kind": "count",
                "base_unit": "bag",
                "packs": [],
            }
        )


@pytest.mark.integration
def test_store_creation_seeds_only_unconfirmed_fulfilment_and_packing(identity):
    factory, actor = identity
    with factory() as db:
        merchant = db.get(User, actor)
        merchant.role = RoleType.MERCHANT
        merchant.phone = "08030000001"
        db.commit()
        result = StoreManager(merchant).create_store(
            StoreCreateRequest(
                store_name=f"Shipping review {uuid4()}",
                location="12 Lagos Road, Akure, Ondo",
                business_hours={"mon": ["09:00", "17:00"]},
            ),
            db,
        )
        store_id = result["data"]["id"]
        try:
            saved = packing.read(db, store_id)
            assert saved == {
                "revision": 0,
                **packing.Settings().model_dump(mode="json"),
            }
            public = fulfilment.public(db, store_id)
            assert public["terms"] == fulfilment.defaults()
            assert not public["terms"]["pickup"]["physical_location_confirmed"]
            assert public["terms"]["pickup"]["fee_minor"] is None
            assert public["terms"]["delivery"]["dispatch_within_days"] is None
            assert db.get(FulfilmentSettings, store_id).revision == 0
            assert db.get(ShippingStoreSettings, store_id).revision == 0
        finally:
            db.delete(db.get(Store, store_id))
            db.commit()


@pytest.mark.integration
def test_zero_revision_drafts_cannot_quote_until_seller_confirms_actual_facts(
    shipping, catalog
):
    factory, actor, cfg = shipping
    store_id = catalog[2]
    buyer_id = uuid4()
    try:
        with factory.begin() as db:
            merchant = db.get(User, actor)
            db.add(
                User(
                    id=buyer_id,
                    email=f"defaults-buyer-{buyer_id.hex[:10]}@example.test",
                    first_name="Synthetic",
                    last_name="Buyer",
                    role=RoleType.BUYER,
                    email_verified=True,
                    is_active=True,
                )
            )
            db.flush()
            store = db.get(Store, store_id)
            store.store_status = StoreStatus.ACTIVE
            store.business_hours = {"mon": ["09:00", "17:00"]}
            product = catalog_service.create_product(
                db,
                merchant,
                catalog_schemas.ProductCreate(
                    name="One 50 kg rice bag",
                    category="Food",
                    quantity_kind="count",
                    base_unit="item",
                    asking_price_minor=10000000,
                    negotiable=False,
                ),
            )
            variant = catalog_service.add_variant(
                db,
                merchant,
                product.id,
                catalog_schemas.VariantCreate(
                    sku="CONFIRMED-50KG-BAG",
                    units=[
                        catalog_schemas.UnitCreate(name="item", base_units_per_unit="1")
                    ],
                ),
            )
            unit = db.scalar(
                __import__("sqlalchemy")
                .select(CatalogUnit)
                .where(CatalogUnit.variant_id == variant.id)
            )
            catalog_service.move_stock(
                db,
                merchant,
                variant.id,
                catalog_schemas.MovementCreate(
                    command_id=uuid4(),
                    unit_id=unit.id,
                    kind="restock",
                    quantity="1",
                    reason="Synthetic review stock",
                ),
            )
            product.state = "published"
            cart.put_item(
                db,
                buyer_id,
                cart_schemas.PutItem(
                    product_id=product.id,
                    variant_id=variant.id,
                    unit_id=unit.id,
                    quantity="1",
                    expected_revision=0,
                ),
            )
            profile = packing.Profile(
                id=uuid4(),
                name="Merchant-confirmed 50 kg bag",
                category_id=1,
                quantity_kind="count",
                base_unit="item",
                content_weight_kg_per_base="50",
                packs=[
                    packing.Pack(
                        capacity="1",
                        tare_weight_kg="0.2",
                        dimensions_cm={"length": "60", "width": "40", "height": "30"},
                    )
                ],
            )
            config = packing.Settings(
                origin=origin(), profiles=[profile], default_profile_ids=[profile.id]
            ).model_dump(mode="json")
            terms = fulfilment_schemas.Terms(
                delivery={"enabled": True, "coverage": "nationwide"},
                pickup={
                    "enabled": True,
                    "physical_location_confirmed": True,
                    "address": origin()["line"],
                    "fee_minor": 0,
                    "ready_within_days": 1,
                },
            ).model_dump(mode="json")
            db.add(ShippingStoreSettings(store_id=store_id, revision=0, config=config))
            db.add(FulfilmentSettings(store_id=store_id, revision=0, config=terms))
            db.flush()
            assert packing.read(db, store_id)["origin"] is None
            assert fulfilment.public(db, store_id)["terms"] == fulfilment.defaults()
        provider = API()
        command = schemas.CheckoutRates(
            client_id=uuid4(), store_id=store_id, address=origin()
        )
        with pytest.raises(HTTPException, match="Delivery is not enabled"):
            asyncio.run(
                shipping_service.checkout_rates(
                    factory, buyer_id, command, cfg, adapter=provider
                )
            )
        with factory.begin() as db:
            merchant = db.get(User, actor)
            # The same payload now represents an explicit merchant confirmation.
            # Revision zero must advance even when the saved draft is identical.
            confirmed = fulfilment.update(
                db, merchant, fulfilment_schemas.Update(expected_revision=0, **terms)
            )
            assert (
                confirmed["revision"] == 1
                and confirmed["terms"]["pickup"]["physical_location_confirmed"]
            )
        with pytest.raises(HTTPException, match="(?i)(pickup|collection|address)"):
            asyncio.run(
                shipping_service.checkout_rates(
                    factory, buyer_id, command, cfg, adapter=provider
                )
            )
        with factory.begin() as db:
            confirmed = packing.update(
                db, db.get(User, actor), packing.Update(expected_revision=0, **config)
            )
            assert confirmed["revision"] == 1
            plan = packing.plan(db, buyer_id, store_id)
            assert (
                plan["origin"]["city"] == "Akure" and plan["origin"]["state"] == "Ondo"
            )
            assert plan["parcels"][0]["package_items"][0]["unit_weight_kg"] == "50.200"
            assert plan["parcels"][0]["dimensions_cm"] == {
                "length": "60",
                "width": "40",
                "height": "30",
            }
    finally:
        with factory.begin() as db:
            from api.modules.shipping.models import ShippingOperation

            db.execute(
                delete(ShippingOperation).where(ShippingOperation.actor_id == buyer_id)
            )
            db.execute(delete(Cart).where(Cart.owner_id == buyer_id))
            db.execute(delete(User).where(User.id == buyer_id))
