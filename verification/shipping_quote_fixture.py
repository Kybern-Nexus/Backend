"""Real database quotes for commerce tests; only provider I/O is synthetic."""

import asyncio
import base64
import json
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete

from api.modules.catalog.models import CatalogProduct
from api.modules.commerce import service as cart_service
from api.modules.commerce.fulfilment_schemas import Choice
from api.modules.shipping import packing, schemas, service
from api.modules.shipping.models import ShippingBudget, ShippingOperation
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.test_shipping_preparation import API


@pytest.fixture
def delivery_quote(buyer_cart, monkeypatch):
    ctx, _ = buyer_cart
    factory, merchant, buyer, store_id = ctx[:4]
    cfg = settings.model_copy(
        update={
            "SHIPPING_PROVIDER": "shipbubble",
            "SHIPPING_ENABLED": True,
            "SHIPPING_ALLOWED_CITIES": [],
            "SHIPPING_ALLOWED_STATES": [],
            "SHIPBUBBLE_API_KEY": SecretStr("sb_sandbox_synthetic"),
            "SHIPPING_ENCRYPTION_KEYS": SecretStr(
                json.dumps({"v1": base64.b64encode(b"7" * 32).decode()})
            ),
        }
    )
    monkeypatch.setattr("api.v1.utils.config.settings", cfg)

    def quote(address, *, fee, revision):
        address = {**address, "country": "NG"}
        with factory.begin() as db:
            current = cart_service.view(db, buyer)
            group = next(g for g in current["stores"] if g["store_id"] == str(store_id))
            profiles, assignments = [], []
            for item in group["items"]:
                product = db.get(CatalogProduct, UUID(item["product_id"]))
                ident = uuid4()
                profiles.append(
                    packing.Profile(
                        id=ident,
                        name=product.name,
                        category_id=1,
                        quantity_kind=product.quantity_kind,
                        base_unit=product.base_unit,
                        content_weight_kg_per_base="1",
                        packs=[
                            packing.Pack(
                                capacity="100",
                                tare_weight_kg="0.05",
                                dimensions_cm={
                                    "length": "30",
                                    "width": "20",
                                    "height": "15",
                                },
                            )
                        ],
                    )
                )
                assignments.append(
                    packing.Assignment(variant_id=item["variant_id"], profile_id=ident)
                )
            old = packing.read(db, store_id)
            packing.update(
                db,
                db.get(User, merchant),
                packing.Update(
                    expected_revision=old["revision"],
                    origin=address,
                    profiles=profiles,
                    assignments=assignments,
                ),
            )

        class Rates(API):
            async def rates(self, body):
                raw = await super().rates(body)
                for option in raw["options"]:
                    option.update(customer_rate_minor=fee, wallet_debit_minor=fee)
                return raw

        api = Rates()
        api.city, api.state = address["city"], address["state"]
        result = asyncio.run(
            service.checkout_rates(
                factory,
                buyer,
                schemas.CheckoutRates(
                    client_id=uuid4(), store_id=store_id, address=address
                ),
                cfg,
                adapter=api,
            )
        )
        assert result["state"] == "complete", result
        option = result["result"]["selected_option"]
        return Choice(
            method="delivery",
            expected_settings_revision=revision,
            expected_fee_minor=option["customer_rate_minor"],
            address=address,
            shipping_quote_id=result["id"],
            shipping_option_id=option["option_id"],
        )

    try:
        yield quote
    finally:
        with factory.begin() as db:
            db.execute(
                delete(ShippingOperation).where(ShippingOperation.actor_id == buyer)
            )
            db.execute(
                delete(ShippingBudget).where(ShippingBudget.scope == service.scope(cfg))
            )
