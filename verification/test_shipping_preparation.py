"""Owned encrypted shipping preparation on PostgreSQL; no external provider writes."""

# ruff: noqa: F401
import asyncio
import base64
import json
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import delete, select, func

from verification.test_catalog import catalog, identity, work
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.shipbubble_adapter import (
    ShipbubblePreparation,
    canonical_address,
    canonical_rates,
)
from api.modules.shipping.money import minor_from_major
from api.modules.shipping import schemas, service, crypto
from api.modules.shipping.models import (
    ShippingOperation as Operation,
    ShippingBudget as Budget,
)
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def shipping(catalog):
    factory, actor, store = catalog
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
    with factory.begin() as db:
        db.get(Store, store).store_name = "Synthetic shipping store"
        user = db.get(User, actor)
        user.first_name = "Synthetic"
        user.last_name = "Merchant"
        user.email_verified = True
    try:
        yield factory, actor, cfg
    finally:
        with factory.begin() as db:
            from api.modules.shipping.models import ShippingBooking, ShippingBookingRead

            ids = select(ShippingBooking.id).where(ShippingBooking.actor_id == actor)
            from api.modules.shipping.models import (
                ShippingTrackingCursor,
                ShippingWebhookIntake,
            )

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
            db.execute(delete(ShippingBooking).where(ShippingBooking.actor_id == actor))
            db.execute(delete(Operation).where(Operation.actor_id == actor))
            db.execute(delete(Budget).where(Budget.scope == service.scope(cfg)))


class API:
    def __init__(self):
        self.posts = 0
        self.fail = False
        self.city = "Akure"
        self.state = "Ondo"
        self.country = "NG"
        self.calls = []

    async def close(self):
        pass

    async def categories(self):
        return [{"id": 1, "name": "Fashion"}]

    async def validate_address(self, body):
        self.posts += 1
        self.calls.append(body)
        if self.fail:
            raise TimeoutError()
        return canonical_address(
            {
                "address_code": 100 + self.posts,
                "formatted_address": body["address"],
                "country_code": self.country,
                "city": self.city,
                "state": self.state,
            }
        )

    async def rates(self, body):
        self.posts += 1
        self.calls.append(body)
        return canonical_rates(
            {
                "request_token": "synthetic-private-token",
                "couriers": [
                    {
                        "courier_id": "synthetic",
                        "service_code": "same-day",
                        "courier_name": "Synthetic Courier",
                        "currency": "NGN",
                        "rate_card_currency": "NGN",
                        "service_type": body["service_type"],
                        "rate_card_amount": Decimal("1500.25"),
                        "total": Decimal("1400.10"),
                        "vat": Decimal("97.68"),
                        "pickup_eta": "Next working day",
                        "delivery_eta": "Within two working days",
                    }
                ],
            }
        )

    async def book(self, body):
        self.booking = dict(
            provider_reference="SB-synthetic",
            courier_name="Synthetic Courier",
            wallet_debit_minor=140010,
            currency="NGN",
            origin_address=body["origin_address"],
            destination_address=body["destination_address"],
            status="pending",
        )
        return dict(self.booking)

    async def shipment(self, reference):
        assert reference == "SB-synthetic"
        return dict(self.booking)


def reset(case):
    factory, _, cfg = case
    with factory.begin() as db:
        row = db.get(Budget, service.scope(cfg))
        if row:
            row.next_at = utcnow() - timedelta(seconds=1)
            row.lease_until = None


def address(purpose="origin", **changes):
    return schemas.Address(
        **(
            {
                "client_id": uuid4(),
                "acknowledged": True,
                "purpose": purpose,
                "label": purpose.title(),
                "line": "22 Synthetic Street",
                "city": "Akure",
                "state": "Ondo",
                "phone": "08000000001",
            }
            | changes
        )
    )


def prepare(case, kind, body, api):
    reset(case)
    return asyncio.run(
        service.prepare(case[0], case[1], kind, body, case[2], adapter=api)
    )


def quote_case(case, api):
    asyncio.run(service.categories(case[0], case[1], case[2], adapter=api))
    first = prepare(case, "address", address(), api)
    last = prepare(case, "address", address("destination"), api)
    return schemas.Quote(
        client_id=uuid4(),
        acknowledged=True,
        origin_id=first["id"],
        destination_id=last["id"],
        category_id=1,
        pickup_date=(utcnow() + timedelta(days=1)).date(),
        package_items=[
            {
                "name": "Cotton shirt",
                "description": "One packaged shirt",
                "quantity": 1,
                "unit_weight_kg": "0.250",
                "unit_amount_minor": 100025,
            }
        ],
        dimensions_cm={"length": "12", "width": "10", "height": "5"},
    )


def test_owned_address_is_encrypted_and_repeated_command_does_not_spend_again(shipping):
    api = API()
    command = address()
    first = prepare(shipping, "address", command, api)
    assert first["state"] == "complete" and first["result"]["city"] == "Akure"
    assert prepare(shipping, "address", command, api) == first and api.posts == 1
    with shipping[0]() as db:
        row = db.get(Operation, UUID(first["id"]))
        assert "Synthetic Street" not in row.encrypted_request + row.encrypted_response
        assert "address_code" not in json.dumps(first, default=str)
        with pytest.raises(HTTPException):
            service.owned(db, uuid4(), row.id, shipping[2])
    with pytest.raises(HTTPException):
        prepare(
            shipping,
            "address",
            command.model_copy(update={"line": "Changed test street"}),
            api,
        )
    assert api.posts == 1


def test_quotes_preserve_distinct_exact_prices_and_do_not_authorize_checkout(shipping):
    api = API()
    body = quote_case(shipping, api)
    value = prepare(shipping, "quote", body, api)
    assert value["state"] == "complete"
    option = value["result"]["options"][0]
    assert (
        option["customer_rate_minor"] == 150025
        and option["wallet_debit_minor"] == 140010
        and option["vat_minor"] == 9768
    )
    assert (
        value["result"]["checkout_usable"]
        is value["result"]["booking_available"]
        is False
    )
    assert "synthetic-private-token" not in json.dumps(value, default=str)
    assert api.calls[-1]["package_items"][0]["unit_amount_minor"] == 100025
    assert api.calls[-1]["destination_reference"] == 102
    assert prepare(shipping, "quote", body, api) == value and api.posts == 3


def test_optional_location_restrictions_are_enforced_when_explicitly_configured(
    shipping,
):
    shipping = (
        shipping[0],
        shipping[1],
        shipping[2].model_copy(
            update={
                "SHIPPING_ALLOWED_CITIES": ["Akure"],
                "SHIPPING_ALLOWED_STATES": ["Ondo"],
            }
        ),
    )
    api = API()
    api.city = "Lagos"
    result = prepare(shipping, "address", address(), api)
    assert result["state"] == "review" and "result" not in result
    assert "outside the configured delivery restrictions" in result["message"]


def test_timeout_is_retained_and_never_automatically_resubmitted(shipping):
    api = API()
    api.fail = True
    command = address()
    assert prepare(shipping, "address", command, api)["state"] == "unknown"
    assert (
        prepare(shipping, "address", command, api)["state"] == "unknown"
        and api.posts == 1
    )


def test_consent_and_disabled_configuration_reject_before_provider(
    shipping,
):
    api = API()
    for change in [{"acknowledged": False}]:
        with pytest.raises(HTTPException):
            prepare(shipping, "address", address(**change), api)
    for change in [
        {"SHIPPING_ENABLED": False},
    ]:
        with pytest.raises(ValueError):
            asyncio.run(
                service.prepare(
                    shipping[0],
                    shipping[1],
                    "address",
                    address(),
                    shipping[2].model_copy(update=change),
                    adapter=api,
                )
            )
    assert api.posts == 0


def test_expired_address_cannot_be_used_for_new_quote(shipping):
    api = API()
    body = quote_case(shipping, api)
    with shipping[0].begin() as db:
        row = db.get(Operation, body.origin_id)
        row.created_at = utcnow() - timedelta(days=8)
        row.expires_at = utcnow() - timedelta(seconds=1)
    with pytest.raises(HTTPException):
        prepare(shipping, "quote", body, api)
    assert api.posts == 2


def test_shared_account_budget_rejects_parallel_requests_before_second_post(shipping):
    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        class Delayed(API):
            async def validate_address(self, body):
                started.set()
                await release.wait()
                return await super().validate_address(body)

        api = Delayed()
        factory, actor, cfg = shipping
        body = address()
        task = asyncio.create_task(
            service.prepare(factory, actor, "address", body, cfg, adapter=api)
        )
        await asyncio.wait_for(started.wait(), 5)
        try:
            with pytest.raises(HTTPException) as failure:
                await service.prepare(
                    factory, actor, "address", address("destination"), cfg, adapter=api
                )
            assert failure.value.status_code == 429
            assert (
                await service.prepare(factory, actor, "address", body, cfg, adapter=api)
            )["state"] == "submitting"
        finally:
            release.set()
        assert (await task)["state"] == "complete" and api.posts == 1

    asyncio.run(run())


def test_transport_only_supports_documented_preparation_paths(shipping):
    async def run():
        requests = []

        def response(request):
            requests.append(request)
            if request.url.path.endswith("/categories"):
                data = [{"category_id": 1, "category": "Fashion"}]
            elif request.url.path.endswith("/validate"):
                data = {
                    "address_code": 1,
                    "country_code": "NG",
                    "city": "Akure",
                    "state": "Ondo",
                    "formatted_address": "Synthetic street",
                }
            else:
                data = {"request_token": "synthetic", "couriers": []}
            return httpx.Response(200, json={"status": "success", "data": data})

        api = ShipbubblePreparation(
            shipping[2], transport=httpx.MockTransport(response)
        )
        try:
            assert await api.categories() == [{"id": 1, "name": "Fashion"}]
            await api.validate_address({"address": "synthetic"})
            await api.rates(
                {
                    "origin_reference": 1,
                    "destination_reference": 2,
                    "pickup_date": "2026-11-20",
                    "category_id": 1,
                    "service_type": "pickup",
                    "package_items": [
                        {
                            "name": "shirt",
                            "description": "cotton",
                            "unit_weight_kg": "0.25",
                            "unit_amount_minor": 100025,
                            "quantity": 1,
                        }
                    ],
                    "dimensions_cm": {"length": "10", "width": "5", "height": "2"},
                }
            )
        finally:
            await api.close()
        assert [r.url.path for r in requests] == [
            "/v1/shipping/labels/categories",
            "/v1/shipping/address/validate",
            "/v1/shipping/fetch_rates",
        ]
        assert all(r.url.host == "api.shipbubble.com" for r in requests)
        payload = json.loads(requests[-1].content)
        assert payload["package_items"][0]["unit_amount"] == "1000.25"
        assert payload["reciever_address_code"] == 2

    asyncio.run(run())


@pytest.mark.parametrize("amount", [True, 1.2, "1.001", "NaN", "-1"])
def test_invalid_provider_money_is_rejected(amount):
    with pytest.raises(ValueError):
        minor_from_major(amount)


@pytest.mark.skipif(
    __import__("os").getenv("MARTSPLAZA_SHIPPING_BROWSER") != "1",
    reason="Explicit shipping browser opt-in",
)
def test_merchant_browser_validates_addresses_and_compares_quotes(
    shipping, monkeypatch, catalog
):
    import os, socket, subprocess, threading, time
    from pathlib import Path
    import uvicorn
    from fastapi import FastAPI
    from api.infrastructure.identity import http as auth, sessions
    from api.infrastructure.clients import create_redis_client
    from api.v1.app.cart.managers import cart_manager
    from api.v1.database.db import get_db
    from api.v1.app.router.routers import api_router
    from api.modules.shipping import http
    import api.v1.utils.config as configuration

    factory, actor, cfg = shipping
    from verification.test_catalog import seeded
    product_id, variant_id, unit_id = seeded(catalog)
    cfg = cfg.model_copy(
        update={
            "SHIPPING_BOOKING_ENABLED": True,
            "SHIPPING_ALLOWED_CITIES": ["*"],
            "SHIPPING_ALLOWED_STATES": ["*"],
        }
    )
    cfg = cfg.model_copy(
        update={
            "CORS_ORIGINS": ["http://127.0.0.1:3011"],
            "SHIPPING_API_MIN_INTERVAL_SECONDS": 1,
        }
    )
    monkeypatch.setattr(auth, "settings", cfg)
    monkeypatch.setattr(configuration, "settings", cfg)
    monkeypatch.setattr(http, "settings", cfg)
    monkeypatch.setattr(http, "SessionLocal", factory)
    monkeypatch.setattr(cart_manager, "response", create_redis_client(cfg))
    api = API()
    monkeypatch.setattr(service, "adapter_for", lambda config: api)
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[http.limit] = lambda: None

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, actor), cfg)
        data = {
            "cookieName": sessions.cookie_names(cfg)["access"],
            "access": pair.access,
            "selection": {"product_id": str(product_id), "variant_id": str(variant_id), "unit_id": str(unit_id), "quantity": "1", "expected_revision": 0},
        }
    for port in (3011, 8809):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                raise AssertionError(
                    f"Isolated browser port {port} already in use; refusing to reuse a running server"
                )
        except OSError:
            pass
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=8809, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    backend_root = Path(__file__).resolve().parents[1]
    frontend_root = Path(
        os.getenv("MARTSPLAZA_FRONTEND_PATH", str(backend_root.parent / "Frontend"))
    )
    artifacts = backend_root / "var/private/validation"
    artifacts.mkdir(parents=True, exist_ok=True)
    data["artifacts"] = str(artifacts)
    logs = artifacts / "shipping-browser-server.log"
    environment = {
        **os.environ,
        "API_INTERNAL_URL": "http://127.0.0.1:8809",
        "SITE_INDEXING_ENABLED": "false",
    }
    with logs.open("w") as log:
        os.chmod(logs, 0o600)
        front = subprocess.Popen(
            [
                "node",
                "node_modules/next/dist/bin/next",
                "start",
                "--hostname",
                "127.0.0.1",
                "--port",
                "3011",
            ],
            cwd=frontend_root,
            env=environment,
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(100):
                assert front.poll() is None, (
                    "Frontend test server exited before readiness; inspect the private startup log"
                )
                try:
                    with socket.create_connection(("127.0.0.1", 3011), timeout=0.2):
                        if server.started:
                            break
                except OSError:
                    pass
                time.sleep(0.2)
            result = subprocess.run(
                ["node", "e2e/shipping-test-runtime.mjs"],
                cwd=frontend_root,
                input=json.dumps(data),
                text=True,
                capture_output=True,
                timeout=150,
            )
            assert result.returncode == 0, result.stderr[-3000:]
        finally:
            front.terminate()
            try:
                front.wait(timeout=10)
            except subprocess.TimeoutExpired:
                front.kill()
                front.wait()
            server.should_exit = True
            thread.join(timeout=10)
            from verification.receipt_cleanup import clear_receipt_work
            from api.modules.commerce.order_models import CheckoutOrder
            from api.modules.commerce.models import Cart, CheckoutReview
            with factory.begin() as db:
                clear_receipt_work(db, [actor])
                db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == actor))
                db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == actor))
                db.execute(delete(Cart).where(Cart.owner_id == actor))

    assert api.posts == 6


def test_access_revoked_during_provider_call_retains_response_without_disclosing_it(
    shipping,
):
    class Revoked(API):
        async def validate_address(self, body):
            value = await super().validate_address(body)
            with shipping[0].begin() as db:
                db.get(User, shipping[1]).is_active = False
            return value

    api = Revoked()
    with pytest.raises(HTTPException):
        prepare(shipping, "address", address(), api)
    with shipping[0]() as db:
        row = db.scalar(select(Operation).where(Operation.actor_id == shipping[1]))
        assert row.state == "complete" and row.encrypted_response
        assert "Synthetic Street" not in row.encrypted_response
    assert api.posts == 1


@pytest.mark.parametrize(
    "city,state",
    [("Ikeja", "Lagos"), ("Abuja", "FCT"), ("Kano", "Kano"), ("Ifedore", "Ondo")],
)
def test_default_nationwide_policy_accepts_provider_validated_nigerian_locations(
    shipping, city, state
):
    api = API()
    api.city, api.state = city, state
    result = prepare(shipping, "address", address(city=city, state=state), api)
    assert result["state"] == "complete"
    assert result["result"]["city"] == city and result["result"]["state"] == state
    assert result["result"]["country"] == "NG"


def test_optional_state_filter_does_not_require_a_city_filter(shipping):
    config = shipping[2].model_copy(update={"SHIPPING_ALLOWED_STATES": ["Lagos"]})
    assert service.allowed("Ikeja", "Lagos", config)
    assert service.allowed("Lekki", "Lagos", config)
    assert not service.allowed("Kano", "Kano", config)


def test_owner_wildcard_configuration_allows_nationwide_locations(shipping):
    config = shipping[2].model_copy(
        update={"SHIPPING_ALLOWED_CITIES": ["*"], "SHIPPING_ALLOWED_STATES": ["*"]}
    )
    assert service.allowed("Ikeja", "Lagos", config)
    assert service.allowed("Kano", "Kano", config)
    assert service.allowed("Abuja", "FCT", config)


def test_nationwide_default_still_rejects_provider_locations_outside_nigeria(shipping):
    api = API()
    api.country = "GH"
    result = prepare(shipping, "address", address(), api)
    assert result["state"] == "review"
