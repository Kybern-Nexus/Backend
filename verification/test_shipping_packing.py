"""Packing acceptance cases use actual quantities, current prices and fenced quotes."""

# ruff: noqa: F401, F811
import asyncio
import json
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete

from api.modules.catalog.models import CatalogUnit
from api.modules.commerce import schemas as cart_schemas
from api.modules.commerce import service as cart_service
from api.modules.commerce.models import Cart, FulfilmentSettings
from api.modules.shipping import crypto, packing, schemas, service
from api.modules.shipping.checkout_quotes import select_rate, validate_snapshot
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_catalog import catalog, identity, seeded, work
from verification.test_shipping_preparation import API, shipping


def profile(**values):
    return packing.Profile.model_validate(
        {
            "id": str(uuid4()),
            "name": "Measured food pouch",
            "category_id": 1,
            "quantity_kind": "measure",
            "base_unit": "kg",
            "content_weight_kg_per_base": "1",
            "packs": [
                {
                    "capacity": "10",
                    "tare_weight_kg": "0.050",
                    "dimensions_cm": {"length": "30", "width": "20", "height": "10"},
                }
            ],
            **values,
        }
    )


def test_fractional_content_does_not_become_capacity():
    parcels = packing.split(
        profile(),
        Decimal("7.5"),
        100001,
        name="Rice",
        description="Premium rice",
        line_key="rice",
    )
    assert len(parcels) == 1
    assert parcels[0]["capacity"] == "10"
    assert parcels[0]["content_quantity"] == "7.5"
    assert parcels[0]["package_items"][0]["unit_weight_kg"] == "7.550"
    assert parcels[0]["package_items"][0]["unit_amount_minor"] == 100001


def test_split_keeps_exact_money_and_quantity_and_rounds_weight_up():
    parcels = packing.split(
        profile(base_unit="litre", content_weight_kg_per_base="0.111111"),
        Decimal("27.5"),
        100001,
        name="Rice",
        description="Premium rice",
        line_key="rice",
    )
    assert [Decimal(p["content_quantity"]) for p in parcels] == [
        Decimal(10),
        Decimal(10),
        Decimal("7.5"),
    ]
    assert sum(p["package_items"][0]["unit_amount_minor"] for p in parcels) == 100001
    assert parcels[2]["package_items"][0]["unit_weight_kg"] == "0.884"


def test_counted_products_use_three_pack_and_single():
    p = profile(
        quantity_kind="count",
        base_unit="item",
        content_weight_kg_per_base="0.2",
        packs=[
            {
                "capacity": str(n),
                "tare_weight_kg": ".05",
                "dimensions_cm": {"length": "30", "width": "20", "height": "10"},
            }
            for n in (1, 3)
        ],
    )
    result = packing.split(
        p,
        Decimal(4),
        900001,
        name="Shirt",
        description="Cotton shirt",
        line_key="shirt",
    )
    assert [r["content_quantity"] for r in result] == ["3", "1"]
    assert [r["capacity"] for r in result] == ["3", "1"]
    assert sum(r["package_items"][0]["unit_amount_minor"] for r in result) == 900001


def test_backend_rate_choice_does_not_invent_unknown_transit():
    from types import SimpleNamespace

    cfg = SimpleNamespace(SHIPPING_SELECTION_PRICE_WEIGHT=0.6)
    options = [
        {"option_id": "a", "customer_rate_minor": 1000, "delivery_estimate": "Unknown"},
        {
            "option_id": "b",
            "customer_rate_minor": 1000,
            "delivery_estimate": "1-2 days",
        },
    ]
    assert select_rate(options, cfg)[0]["option_id"] == "b"


@pytest.mark.integration
@pytest.mark.parametrize(
    "assignment_mode",
    [
        "explicit",
        "default",
        "override",
        "unconfirmed",
        "missing",
        "bad_weight",
        "bad_category",
    ],
)
def test_real_cart_quote_freezes_parcels_address_and_current_amounts(
    shipping, catalog, assignment_mode
):
    factory, actor, cfg = shipping
    store_id = catalog[2]
    product, variant, unit = seeded(catalog)
    p = profile(category_id=999 if assignment_mode == "bad_category" else 1)
    other = profile(name="Unrelated kg default")
    buyer_id = uuid4()
    address = {
        "recipient": "Synthetic Buyer",
        "phone": "08030000001",
        "line": "10 Synthetic Market Road",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }
    try:
        with factory.begin() as db:
            user = db.get(User, actor)
            from api.v1.app.enums.enums import RoleType, StoreStatus

            db.add(
                User(
                    id=buyer_id,
                    email=f"packing-buyer-{buyer_id.hex[:10]}@example.test",
                    first_name="Synthetic",
                    last_name="Buyer",
                    role=RoleType.BUYER,
                    email_verified=True,
                    is_active=True,
                )
            )
            db.flush()
            db.get(Store, store_id).store_status = StoreStatus.ACTIVE
            from api.modules.commerce.fulfilment import defaults

            terms = defaults()
            terms["delivery"].update(enabled=True, coverage="nationwide")
            db.add(FulfilmentSettings(store_id=store_id, revision=1, config=terms))
            packing.update(
                db,
                user,
                packing.Update(
                    expected_revision=0,
                    origin=address,
                    profiles=[]
                    if assignment_mode == "missing"
                    else [p, other]
                    if assignment_mode == "override"
                    else [p],
                    assignments=[
                        packing.Assignment(variant_id=variant, profile_id=p.id)
                    ]
                    if assignment_mode
                    in {"explicit", "override", "bad_weight", "bad_category"}
                    else [],
                    default_profile_ids=[p.id]
                    if assignment_mode == "default"
                    else [other.id]
                    if assignment_mode == "override"
                    else [],
                ),
            )
            cart_service.put_item(
                db,
                buyer_id,
                cart_schemas.PutItem(
                    product_id=product,
                    variant_id=variant,
                    unit_id=unit,
                    quantity="7.5",
                    expected_revision=0,
                ),
            )
        if assignment_mode == "bad_weight":
            from api.modules.shipping.models import ShippingStoreSettings

            with factory.begin() as db:
                row = db.get(ShippingStoreSettings, store_id)
                saved = json.loads(json.dumps(row.config))
                saved["profiles"][0]["content_weight_kg_per_base"] = "0.5"
                row.config = saved
        api = API()
        command = schemas.CheckoutRates(
            client_id=uuid4(), store_id=store_id, address=address
        )
        if assignment_mode in {"unconfirmed", "missing", "bad_weight", "bad_category"}:
            with pytest.raises(HTTPException) as failure:
                asyncio.run(
                    service.checkout_rates(factory, buyer_id, command, cfg, adapter=api)
                )
            assert failure.value.status_code in {409, 422}
            return
        result = asyncio.run(
            service.checkout_rates(factory, buyer_id, command, cfg, adapter=api)
        )
        assert result["state"] == "complete", result
        assert result["result"]["parcel_count"] == 1
        assert len(result["result"]["options"]) == 1
        assert (
            result["result"]["selected_option"]["courier_name"] == "MartsPlaza delivery"
        )
        with factory.begin() as db:
            from api.modules.shipping.models import ShippingOperation

            op = db.get(ShippingOperation, UUID(result["id"]))
            frozen = json.loads(
                crypto.open_text(op.encrypted_request, service.aad(op, "request"), cfg)
            )["packing"]
            assert frozen["lines"][0]["shipping"]["profile"]["id"] == str(p.id)
            assert frozen["parcels"][0]["category_id"] == p.category_id
            response = json.loads(
                crypto.open_text(
                    op.encrypted_response, service.aad(op, "response"), cfg
                )
            )
            assert (
                response["parcels"][0]["request"]["package_items"][0][
                    "unit_amount_minor"
                ]
                == 750000
            )
            assert (
                response["parcels"][0]["request"]["package_items"][0]["unit_weight_kg"]
                == "7.550"
            )
            from types import SimpleNamespace

            choice = SimpleNamespace(address=schemas.CheckoutAddress(**address))
            validate_snapshot(db, op, choice, cfg)
            choice.address = schemas.CheckoutAddress(**{**address, "city": "Ilesa"})
            with pytest.raises(HTTPException, match="address changed"):
                validate_snapshot(db, op, choice, cfg)
            choice.address = schemas.CheckoutAddress(**address)
            cart = db.get(Cart, buyer_id)
            cart.items = [{**cart.items[0], "quantity": "5"}]
            with pytest.raises(
                HTTPException, match="basket or shipping details changed"
            ):
                validate_snapshot(db, op, choice, cfg)
    finally:
        with factory.begin() as db:
            from api.modules.shipping.models import ShippingOperation

            db.execute(
                delete(ShippingOperation).where(ShippingOperation.actor_id == buyer_id)
            )
            db.execute(delete(Cart).where(Cart.owner_id == buyer_id))
            db.execute(delete(User).where(User.id == buyer_id))
            db.execute(
                delete(FulfilmentSettings).where(
                    FulfilmentSettings.store_id == store_id
                )
            )


from verification.test_marketplace_cart import body as cart_body
from verification.test_marketplace_cart import buyer_cart, chat


@pytest.fixture
def paid_delivery(shipping, buyer_cart, monkeypatch):
    from datetime import timedelta

    from sqlalchemy import select

    from api.infrastructure.jobs.models import utcnow
    from api.modules.commerce import checkout, orders
    from api.modules.commerce.fulfilment_schemas import Address, Choice
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping.models import (
        ShippingBooking,
        ShippingBookingRead,
        ShippingOperation,
        ShippingTrackingCursor,
        ShippingWebhookIntake,
    )
    from api.v1.app.enums.enums import StoreStatus
    from verification.test_commerce_ledger import begin, evidence, observe

    factory, merchant, cfg = shipping
    cfg = cfg.model_copy(
        update={
            "SHIPPING_BOOKING_ENABLED": True,
            "SHIPPING_API_MIN_INTERVAL_SECONDS": 1,
        }
    )
    monkeypatch.setattr("api.v1.utils.config.settings", cfg)
    ctx, _ = buyer_cart
    store_id, buyer = ctx[3], ctx[2]
    address = {
        "recipient": "Synthetic Buyer",
        "phone": "08030000001",
        "line": "10 Synthetic Market Road",
        "city": "Akure",
        "state": "Ondo",
        "country": "NG",
    }
    p = profile(
        packs=[
            {
                "capacity": "0.5",
                "tare_weight_kg": "0.05",
                "dimensions_cm": {"length": "20", "width": "15", "height": "10"},
            }
        ]
    )
    try:
        with factory.begin() as db:
            db.get(Store, store_id).store_status = StoreStatus.ACTIVE
            from api.modules.commerce.fulfilment import defaults

            terms = defaults()
            terms["delivery"].update(
                enabled=True, coverage="nationwide", dispatch_within_days=1
            )
            db.add(FulfilmentSettings(store_id=store_id, revision=1, config=terms))
            item = cart_body(ctx)
            packing.update(
                db,
                db.get(User, merchant),
                packing.Update(
                    expected_revision=0,
                    origin=address,
                    profiles=[p],
                    assignments=[
                        packing.Assignment(variant_id=item.variant_id, profile_id=p.id)
                    ],
                ),
            )
            cart = cart_service.put_item(db, buyer, item)
        api = API()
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
        selected = result["result"]["selected_option"]
        with factory.begin() as db:
            review = checkout.prepare(
                db,
                buyer,
                cart_schemas.PrepareCheckout(
                    client_id=uuid4(),
                    store_id=store_id,
                    expected_revision=cart["revision"],
                    expected_totals={
                        i["key"]: i["total_minor"] for i in cart["stores"][0]["items"]
                    },
                    fulfilment=Choice(
                        method="delivery",
                        expected_settings_revision=1,
                        expected_fee_minor=selected["customer_rate_minor"],
                        address=Address(**address),
                        shipping_quote_id=result["id"],
                        shipping_option_id=selected["option_id"],
                    ),
                ),
            )
            order = orders.submit(
                db, buyer, UUID(review["id"]), orders.Submit(client_id=uuid4())
            )
        attempt = begin(ctx, order)
        observe(ctx, evidence(ctx, attempt, funded_at=utcnow()), now=utcnow())
        from api.modules.commerce import shipments

        with factory.begin() as db:
            shipments.advance(
                db,
                db.get(User, merchant),
                UUID(order["id"]),
                shipments.Packing(
                    client_id=uuid4(),
                    expected_revision=0,
                    selection_checked=True,
                    packed=True,
                ),
            )
        yield factory, merchant, cfg, UUID(order["id"]), UUID(result["id"]), api
    finally:
        with factory.begin() as db:
            ids = select(ShippingBooking.id).where(ShippingBooking.actor_id == merchant)
            db.execute(
                delete(ShippingWebhookIntake).where(
                    ShippingWebhookIntake.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingTrackingCursor).where(
                    ShippingTrackingCursor.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingBookingRead).where(
                    ShippingBookingRead.booking_id.in_(ids)
                )
            )
            db.execute(
                delete(ShippingBooking).where(ShippingBooking.actor_id == merchant)
            )
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [buyer])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == buyer))
            db.execute(
                delete(ShippingOperation).where(
                    ShippingOperation.actor_id.in_([buyer, merchant])
                )
            )
            db.execute(
                delete(FulfilmentSettings).where(
                    FulfilmentSettings.store_id == store_id
                )
            )


class ParcelAPI(API):
    creates = 0
    fail_booking = False
    extra_cost = 0

    async def book(self, body):
        self.creates += 1
        if self.fail_booking:
            raise TimeoutError()
        return {
            "provider_reference": f"SB-parcel-{self.creates}",
            "courier_name": body["courier_name"],
            "wallet_debit_minor": body["wallet_debit_minor"],
            "currency": "NGN",
            "origin_address": body["origin_address"],
            "destination_address": body["destination_address"],
            "status": "pending",
        }

    async def rates(self, body):
        raw = await super().rates(body)
        for option in raw["options"]:
            option["wallet_debit_minor"] += self.extra_cost
        return raw


def test_paid_two_parcel_booking_uses_frozen_profiles_and_replays_without_charges(
    paid_delivery,
):
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping import booking
    from api.modules.shipping.models import ShippingStoreSettings

    factory, actor, cfg, order_id, _, _ = paid_delivery
    with factory.begin() as db:
        from sqlalchemy import select

        settings_row = db.scalar(
            select(ShippingStoreSettings).where(
                ShippingStoreSettings.store_id
                == db.get(CheckoutOrder, order_id).store_id
            )
        )
        settings_row.config = {**settings_row.config, "profiles": [], "assignments": []}
    api = ParcelAPI()
    result = asyncio.run(
        booking.auto_ship_order(factory, actor, order_id, cfg, adapter=api)
    )
    assert result["parcel_count"] == 2 and api.creates == 2
    assert result["wallet_debit_minor"] == 280020
    again = asyncio.run(
        booking.auto_ship_order(factory, actor, order_id, cfg, adapter=api)
    )
    assert api.creates == 2 and again["parcel_count"] == 2


def test_expired_paid_quote_cost_increase_is_internal_and_never_a_buyer_surcharge(
    paid_delivery,
):
    from datetime import timedelta

    from sqlalchemy import select

    from api.infrastructure.jobs.models import utcnow
    from api.modules.commerce.orchestration_models import FinanceCase
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping import booking
    from api.modules.shipping.models import ShippingOperation

    factory, actor, cfg, order_id, root_id, _ = paid_delivery
    with factory.begin() as db:
        row = db.get(ShippingOperation, root_id)
        row.created_at = utcnow() - timedelta(hours=2)
        row.expires_at = utcnow() - timedelta(hours=1)
        original = db.get(CheckoutOrder, order_id).snapshot
    api = ParcelAPI()
    api.extra_cost = 100000
    with pytest.raises(HTTPException, match="paid delivery fee will not change"):
        asyncio.run(booking.auto_ship_order(factory, actor, order_id, cfg, adapter=api))
    assert api.creates == 0
    with factory() as db:
        assert db.get(CheckoutOrder, order_id).snapshot == original
        case = db.scalar(select(FinanceCase))
        assert case.reason == "shipping_paid_cost_increase" and case.financial_hold


def test_ambiguous_parcel_booking_stops_and_never_resubmits(paid_delivery):
    from api.modules.shipping import booking

    factory, actor, cfg, order_id, _, _ = paid_delivery
    api = ParcelAPI()
    api.fail_booking = True
    with pytest.raises(HTTPException, match="paid delivery fee will not change"):
        asyncio.run(booking.auto_ship_order(factory, actor, order_id, cfg, adapter=api))
    assert api.creates == 1
    with pytest.raises(
        HTTPException, match="existing parcel booking needs confirmation"
    ):
        asyncio.run(booking.auto_ship_order(factory, actor, order_id, cfg, adapter=api))
    assert api.creates == 1


def test_shipping_settings_http_authorization_csrf_and_stale_edits(
    shipping, buyer_cart, browser_redis_lifespan
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity import sessions
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity.http import router as auth_router
    from api.modules.shipping.http import router
    from api.v1.database import db as database
    from api.v1.utils.config import settings

    factory, merchant, _ = shipping
    ctx, _ = buyer_cart
    app = FastAPI(lifespan=browser_redis_lifespan)
    app.include_router(router, prefix="/shipping")
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def db_session():
        with factory() as db:
            yield db

    app.dependency_overrides[database.get_db] = db_session
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, merchant), settings)
        buyer_pair = sessions.create(db, db.get(User, ctx[2]), settings)
    value = packing.Update(expected_revision=0).model_dump(mode="json")
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get("/shipping/settings").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], buyer_pair.access)
        assert client.get("/shipping/settings").status_code == 403
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        assert client.put("/shipping/settings", json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        assert (
            client.put(
                "/shipping/settings",
                json={**value, "store_id": str(ctx[3])},
                headers=headers,
            ).status_code
            == 422
        )
        first = client.get("/shipping/settings")
        assert first.status_code == 200 and "no-store" in first.headers["cache-control"]
        value["origin"] = {
            "recipient": "Synthetic Merchant",
            "phone": "08030000001",
            "line": "10 Synthetic Market Road",
            "city": "Akure",
            "state": "Ondo",
            "country": "NG",
        }
        response = client.put("/shipping/settings", json=value, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["revision"] == 1
        value["origin"]["line"] = "20 Different Market Road"
        assert (
            client.put("/shipping/settings", json=value, headers=headers).status_code
            == 409
        )


def test_provider_location_cannot_silently_move_a_buyer_to_another_state():
    from types import SimpleNamespace

    from api.modules.shipping.checkout_quotes import address_matches, hours

    cfg = SimpleNamespace(SHIPPING_ALLOWED_CITIES=[], SHIPPING_ALLOWED_STATES=[])
    raw = {"provider_reference": 1, "city": "Akure", "state": "Ondo", "country": "NG"}
    assert address_matches(raw, {"state": "Ondo"}, cfg)
    assert not address_matches(raw, {"state": "Lagos"}, cfg)
    assert hours("Within two working days") == 48


def cancel_and_repack(case, quantity="0.5", *, mode="cancel_now"):
    from sqlalchemy import select

    from api.modules.commerce import cancellations, fulfilment_scope, shipments
    from api.modules.commerce.ledger_models import LedgerItem
    from api.modules.commerce.order_models import CheckoutOrder

    factory, merchant, _, order_id, *_ = case
    with factory.begin() as db:
        order = db.get(CheckoutOrder, order_id)
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order_id))
        cancellations.request(
            db,
            order.buyer_id,
            order_id,
            cancellations.Request(
                client_id=uuid4(),
                mode=mode,
                reason="Buyer changes the purchased quantity",
                items=[{"item_id": item.id, "quantity": quantity}],
            ),
        )
        current = fulfilment_scope.plan(db, order)
        tracked = shipments.view(db, order)
        if current["item_quantities"]:
            shipments.advance(
                db,
                db.get(User, merchant),
                order_id,
                shipments.Packing(
                    client_id=uuid4(),
                    expected_revision=tracked["revision"],
                    expected_scope_version=current["scope_version"],
                    selection_checked=True,
                    packed=True,
                ),
            )
        return current


def test_partial_cancellation_automatically_repacks_frozen_rules_and_never_spends_refund_share(
    paid_delivery,
):
    from api.modules.commerce.order_models import CheckoutOrder
    from api.modules.shipping import booking, paid_scope
    from api.modules.shipping.models import ShippingStoreSettings

    factory, merchant, cfg, order_id, *_ = paid_delivery
    current = cancel_and_repack(paid_delivery)
    with factory.begin() as db:
        order = db.get(CheckoutOrder, order_id)
        # Merchant edits after payment must not provide the new parcel measurements.
        row = db.get(ShippingStoreSettings, order.store_id)
        row.config = {**row.config, "profiles": [], "assignments": []}
        from api.modules.catalog.models import CatalogUnit

        unit = db.get(CatalogUnit, UUID(order.snapshot["items"][0]["unit_id"]))
        unit.base_units_per_unit = Decimal(2)
        assert paid_scope.delivery_budget(db, order, current) == 150025
        original = order.snapshot
    api = ParcelAPI()
    result = asyncio.run(
        booking.auto_ship_order(factory, merchant, order_id, cfg, adapter=api)
    )
    assert result["parcel_count"] == 1 and api.creates == 1
    requests = [c for c in api.calls if "package_items" in c]
    assert len(requests) == 1
    assert requests[0]["package_items"][0]["unit_weight_kg"] == "0.550"
    assert requests[0]["package_items"][0]["unit_amount_minor"] == 50000
    assert requests[0]["dimensions_cm"] == {
        "length": "20",
        "width": "15",
        "height": "10",
    }
    again = asyncio.run(
        booking.auto_ship_order(factory, merchant, order_id, cfg, adapter=api)
    )
    assert again["parcel_count"] == 1 and api.creates == 1
    with factory() as db:
        assert db.get(CheckoutOrder, order_id).snapshot == original


def test_partial_cancellation_cost_cannot_consume_cancelled_delivery_refund(
    paid_delivery,
):
    from sqlalchemy import select

    from api.modules.commerce.orchestration_models import FinanceCase
    from api.modules.shipping import booking

    factory, merchant, cfg, order_id, *_ = paid_delivery
    cancel_and_repack(paid_delivery)
    api = ParcelAPI()
    api.extra_cost = 100000
    with pytest.raises(HTTPException, match="paid delivery fee will not change"):
        asyncio.run(
            booking.auto_ship_order(factory, merchant, order_id, cfg, adapter=api)
        )
    assert api.creates == 0
    with factory() as db:
        assert (
            db.scalar(
                select(FinanceCase).where(
                    FinanceCase.reason == "shipping_paid_cost_increase"
                )
            )
            is not None
        )


def test_a_stale_prepared_parcel_cannot_book_after_cancellation_and_repacking(
    paid_delivery,
):
    from api.modules.shipping import booking, paid_parcels

    factory, merchant, cfg, order_id, *_ = paid_delivery
    api = ParcelAPI()
    commands = asyncio.run(
        paid_parcels.prepare(factory, merchant, order_id, cfg, adapter=api)
    )
    cancel_and_repack(paid_delivery)
    ident, option, fee = commands[0]
    with pytest.raises(HTTPException, match="paid parcel scope changed"):
        asyncio.run(
            booking.book(
                factory,
                merchant,
                ident,
                schemas.Book(
                    client_id=uuid4(),
                    acknowledged=True,
                    option_id=option,
                    expected_wallet_debit_minor=fee,
                    order_id=order_id,
                ),
                cfg,
                adapter=api,
            )
        )
    assert api.creates == 0


@pytest.mark.parametrize(
    "mode,quantity", [("cancel_now", "1"), ("wait_for_seller", "0.5")]
)
def test_full_cancellation_or_seller_wait_never_books_parcels(
    paid_delivery, mode, quantity
):
    from api.modules.shipping import booking

    _, merchant, cfg, order_id, *_ = paid_delivery
    cancel_and_repack(paid_delivery, quantity, mode=mode)
    api = ParcelAPI()
    with pytest.raises(HTTPException):
        asyncio.run(
            booking.auto_ship_order(
                paid_delivery[0], merchant, order_id, cfg, adapter=api
            )
        )
    assert api.creates == 0 and api.posts == 0


def test_changed_scope_after_existing_label_does_not_create_second_physical_shipments(
    paid_delivery,
):
    from api.modules.shipping import booking

    factory, merchant, cfg, order_id, *_ = paid_delivery
    api = ParcelAPI()
    asyncio.run(booking.auto_ship_order(factory, merchant, order_id, cfg, adapter=api))
    assert api.creates == 2
    cancel_and_repack(paid_delivery)
    with pytest.raises(HTTPException, match="paid delivery fee will not change"):
        asyncio.run(
            booking.auto_ship_order(factory, merchant, order_id, cfg, adapter=api)
        )
    assert api.creates == 2


def test_paid_service_selection_reserves_budget_for_every_parcel():
    from types import SimpleNamespace

    from api.modules.shipping.checkout_quotes import select_paid_rates

    cfg = SimpleNamespace(SHIPPING_SELECTION_PRICE_WEIGHT=0.1)
    options = [
        {
            "option_id": "fast",
            "customer_rate_minor": 800,
            "wallet_debit_minor": 800,
            "delivery_estimate": "1 day",
        },
        {
            "option_id": "standard",
            "customer_rate_minor": 400,
            "wallet_debit_minor": 400,
            "delivery_estimate": "2 days",
        },
    ]
    selected = select_paid_rates([options, options], 1200, cfg)
    assert [o["option_id"] for o in selected] == ["fast", "standard"]
    assert sum(o["wallet_debit_minor"] for o in selected) == 1200
    assert select_paid_rates([options, options], 799, cfg) is None


def test_mass_content_weight_cannot_be_guessed_or_underdeclared():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="mass base unit"):
        profile(content_weight_kg_per_base="0.5")
    parcel = packing.split(
        profile(),
        Decimal(10),
        100000,
        name="Rice",
        description="10 kg",
        line_key="rice",
    )[0]
    assert parcel["package_items"][0]["unit_weight_kg"] == "10.050"


def test_defaults_must_be_explicit_unique_and_reference_saved_profiles():
    from pydantic import ValidationError

    p, other = profile(), profile(name="Another kg pack")
    assert packing.Settings(profiles=[p]).default_profile_ids == []
    assert packing.Settings(
        profiles=[p], default_profile_ids=[p.id]
    ).default_profile_ids == [p.id]
    with pytest.raises(ValidationError, match="one default"):
        packing.Settings(profiles=[p, other], default_profile_ids=[p.id, other.id])
    with pytest.raises(ValidationError, match="saved default"):
        packing.Settings(profiles=[p], default_profile_ids=[uuid4()])
