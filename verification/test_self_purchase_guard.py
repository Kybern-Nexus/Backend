"""Verification tests for merchant self-purchase prevention and store_id ownership exposure."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.infrastructure.identity import sessions
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import http as commerce_http
from api.modules.commerce import orders_http
from api.modules.commerce import schemas as commerce_schemas
from api.modules.commerce import service as commerce_service
from api.modules.commerce.models import Cart, CheckoutReview
from api.v1.app.enums.enums import RoleType
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.anonymous_user import AnonymousSession, GUEST_COOKIE
from api.v1.app.user.models.user_model import User
from api.v1.app.user.resources import user_resources
from api.v1.database import db as database, registry  # noqa: F401
from api.v1.database.db import engine, get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context
from verification.test_catalog import seeded

pytestmark = pytest.mark.integration

SELF_PURCHASE_DETAIL = "You cannot purchase from your own store"
CART_PATH = "/api/v1/commerce/cart"


@pytest.fixture
def isolated_db(monkeypatch):
    assert engine.url.database == "backend_verify"
    connection = engine.connect()
    outer = connection.begin()
    factory = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    monkeypatch.setattr(database, "SessionLocal", factory)
    try:
        yield factory
    finally:
        outer.rollback()
        connection.close()


def _create_user(factory, *, role: RoleType, password: str | None = None):
    user_id = uuid4()
    email = f"self-purchase-{user_id.hex[:10]}@example.test"
    with factory.begin() as db:
        db.add(
            User(
                id=user_id,
                email=email,
                first_name="Test",
                last_name="Actor",
                role=role,
                email_verified=True,
                is_active=True,
                hashed_password=pwd_context.hash(password) if password else None,
            )
        )
    return user_id, email


def _create_store_and_product(factory, owner_id, *, name_prefix="Merchant"):
    store_id = uuid4()
    with factory.begin() as db:
        db.add(
            Store(
                id=store_id,
                owner_id=owner_id,
                store_name=f"{name_prefix} Store {store_id.hex[:6]}",
                location="Synthetic Lagos",
                address="12 Test Way",
            )
        )
    product_id, variant_id, unit_id = seeded((factory, owner_id, store_id))
    return store_id, product_id, variant_id, unit_id


def _build_app(factory):
    app = FastAPI()
    for router in (
        auth_router,
        user_resources.router,
        commerce_http.router,
        orders_http.router,
    ):
        app.include_router(router)
    app.add_middleware(BrowserBoundary)
    for route in auth_router.routes:
        for dependency in getattr(route, "dependencies", []):
            if isinstance(dependency.dependency, BrowserRateLimit):
                app.dependency_overrides[dependency.dependency] = lambda: None

    def dep():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = dep
    return app


def _authed_client(factory, user_id):
    app = _build_app(factory)
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, user_id), settings, now=utcnow())
    client = TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]})
    names = sessions.cookie_names(settings)
    client.cookies.set(names["access"], pair.access)
    client.cookies.set(names["refresh"], pair.refresh)
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, {"X-CSRF-Token": token}


def test_session_and_user_me_expose_store_id(isolated_db):
    merchant_id, _ = _create_user(isolated_db, role=RoleType.MERCHANT)
    buyer_id, _ = _create_user(isolated_db, role=RoleType.BUYER)
    store_id, _, _, _ = _create_store_and_product(isolated_db, merchant_id)

    merchant_client, _ = _authed_client(isolated_db, merchant_id)
    with merchant_client:
        session_res = merchant_client.get("/api/v1/auth/session")
        assert session_res.status_code == 200
        session_user = session_res.json()["user_data"]
        assert session_user["has_store"] is True
        assert session_user["store_id"] == str(store_id)

        me_res = merchant_client.get("/api/v1/user/me")
        assert me_res.status_code == 200
        me_data = me_res.json()
        assert me_data["has_store"] is True
        assert me_data["store_id"] == str(store_id)

    buyer_client, _ = _authed_client(isolated_db, buyer_id)
    with buyer_client:
        session_res = buyer_client.get("/api/v1/auth/session")
        assert session_res.status_code == 200
        session_user = session_res.json()["user_data"]
        assert session_user["has_store"] is False
        assert session_user["store_id"] is None

        me_res = buyer_client.get("/api/v1/user/me")
        assert me_res.status_code == 200
        me_data = me_res.json()
        assert me_data["has_store"] is False
        assert me_data["store_id"] is None


def test_put_item_rejects_own_store_and_allows_other_store(isolated_db):
    merchant_a, _ = _create_user(isolated_db, role=RoleType.MERCHANT)
    merchant_b, _ = _create_user(isolated_db, role=RoleType.MERCHANT)
    store_a, prod_a, var_a, unit_a = _create_store_and_product(
        isolated_db, merchant_a, name_prefix="Alpha"
    )
    store_b, prod_b, var_b, unit_b = _create_store_and_product(
        isolated_db, merchant_b, name_prefix="Beta"
    )

    client, headers = _authed_client(isolated_db, merchant_a)
    with client:
        # Merchant A cannot add their own product to cart.
        own_res = client.put(
            f"{CART_PATH}/items",
            json={
                "expected_revision": 0,
                "product_id": str(prod_a),
                "variant_id": str(var_a),
                "unit_id": str(unit_a),
                "quantity": "1",
            },
            headers=headers,
        )
        assert own_res.status_code == 422
        assert own_res.json()["detail"] == SELF_PURCHASE_DETAIL

        # Merchant A CAN add Merchant B's product to cart and prepare checkout.
        other_res = client.put(
            f"{CART_PATH}/items",
            json={
                "expected_revision": 0,
                "product_id": str(prod_b),
                "variant_id": str(var_b),
                "unit_id": str(unit_b),
                "quantity": "1",
            },
            headers=headers,
        )
        assert other_res.status_code == 200
        cart_payload = other_res.json()
        assert len(cart_payload["stores"]) == 1
        assert cart_payload["stores"][0]["store_id"] == str(store_b)
        item_b = cart_payload["stores"][0]["items"][0]
        assert item_b["availability"] == "available"

        checkout_res = client.post(
            f"{CART_PATH}/checkouts",
            json={
                "client_id": str(uuid4()),
                "store_id": str(store_b),
                "expected_revision": cart_payload["revision"],
                "expected_totals": {item_b["key"]: item_b["total_minor"]},
            },
            headers=headers,
        )
        assert checkout_res.status_code == 201
        assert checkout_res.json()["snapshot"]["merchandise_subtotal_minor"] == item_b["total_minor"]

    # Confirm store A was never written to Merchant A's cart.
    with isolated_db() as db:
        cart = db.get(Cart, merchant_a)
        assert all(i["store_id"] != str(store_a) for i in cart.items)


def test_legacy_own_store_cart_item_blocked_in_view_put_checkout_and_submit(isolated_db):
    merchant_a, _ = _create_user(isolated_db, role=RoleType.MERCHANT)
    store_a, prod_a, var_a, unit_a = _create_store_and_product(
        isolated_db, merchant_a, name_prefix="Legacy"
    )
    key = commerce_service.selection_key(prod_a, var_a, unit_a, None)

    # Seed a legacy cart containing the merchant's own item.
    with isolated_db.begin() as db:
        db.add(
            Cart(
                owner_id=merchant_a,
                revision=1,
                items=[
                    {
                        "key": key,
                        "product_id": str(prod_a),
                        "variant_id": str(var_a),
                        "unit_id": str(unit_a),
                        "store_id": str(store_a),
                        "agreement_id": None,
                        "quantity": "1",
                        "product_name": "Synthetic rice",
                        "variant_name": "premium",
                        "unit_name": "kg",
                        "store_name": "Legacy Store",
                        "accepted_total_minor": None,
                    }
                ],
            )
        )

    client, headers = _authed_client(isolated_db, merchant_a)
    with client:
        # 1. GET cart marks own-store legacy item unavailable with explicit notice.
        cart_res = client.get(CART_PATH)
        assert cart_res.status_code == 200
        item = cart_res.json()["stores"][0]["items"][0]
        assert item["availability"] == "unavailable"
        assert item["notice"] == "You cannot purchase from your own store."

        # 2. Repeating identical PUT still rejects with 422 (before idempotent early return).
        put_res = client.put(
            f"{CART_PATH}/items",
            json={
                "expected_revision": 1,
                "product_id": str(prod_a),
                "variant_id": str(var_a),
                "unit_id": str(unit_a),
                "quantity": "1",
            },
            headers=headers,
        )
        assert put_res.status_code == 422
        assert put_res.json()["detail"] == SELF_PURCHASE_DETAIL

        # 3. POST /checkouts rejects own-store checkout with 422.
        checkout_res = client.post(
            f"{CART_PATH}/checkouts",
            json={
                "client_id": str(uuid4()),
                "store_id": str(store_a),
                "expected_revision": 1,
                "expected_totals": {key: 100000},
            },
            headers=headers,
        )
        assert checkout_res.status_code == 422
        assert checkout_res.json()["detail"] == SELF_PURCHASE_DETAIL

        # 4. Defense-in-depth: even if a legacy CheckoutReview existed, submit rejects with 422.
        review_id = uuid4()
        now = utcnow()
        with isolated_db.begin() as db:
            db.add(
                CheckoutReview(
                    id=review_id,
                    buyer_id=merchant_a,
                    store_id=store_a,
                    client_id=uuid4(),
                    request={
                        "client_id": str(uuid4()),
                        "store_id": str(store_a),
                        "expected_revision": 1,
                        "expected_totals": {key: 100000},
                    },
                    created_at=now,
                    expires_at=now + timedelta(minutes=10),
                    snapshot={"items": []},
                )
            )

        submit_res = client.post(
            f"{CART_PATH}/checkouts/{review_id}/submit",
            json={"client_id": str(uuid4())},
            headers=headers,
        )
        assert submit_res.status_code == 422
        assert submit_res.json()["detail"] == SELF_PURCHASE_DETAIL


def test_merge_guest_drops_own_store_items_and_preserves_other_stores(isolated_db):
    password = "MerchantMergePassword!123"
    merchant_a, email_a = _create_user(
        isolated_db, role=RoleType.MERCHANT, password=password
    )
    merchant_b, _ = _create_user(isolated_db, role=RoleType.MERCHANT)
    store_a, prod_a, var_a, unit_a = _create_store_and_product(
        isolated_db, merchant_a, name_prefix="Own"
    )
    store_b, prod_b, var_b, unit_b = _create_store_and_product(
        isolated_db, merchant_b, name_prefix="Other"
    )

    # Direct service.merge_guest verification: guest cart has items from Store A and Store B.
    guest_id = uuid4()
    with isolated_db.begin() as db:
        db.add(
            AnonymousSession(
                id=guest_id,
                token_hash=sessions.digest(f"guest-{guest_id.hex}"),
                expires_at=utcnow() + timedelta(days=1),
            )
        )
        db.flush()
        commerce_service.put_item(
            db,
            guest_id,
            commerce_schemas.PutItem(
                expected_revision=0,
                product_id=prod_a,
                variant_id=var_a,
                unit_id=unit_a,
                quantity="1",
            ),
        )
        commerce_service.put_item(
            db,
            guest_id,
            commerce_schemas.PutItem(
                expected_revision=1,
                product_id=prod_b,
                variant_id=var_b,
                unit_id=unit_b,
                quantity="2",
            ),
        )
        commerce_service.merge_guest(db, guest_id, merchant_a)
        db.flush()
        merged = db.get(Cart, merchant_a)
        assert merged is not None
        assert len(merged.items) == 1
        assert merged.items[0]["store_id"] == str(store_b)
        assert merged.items[0]["quantity"] == "2"
        assert db.get(Cart, guest_id) is None

    # End-to-end HTTP login merge also drops own-store items while keeping Store B.
    app = _build_app(isolated_db)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        sess_res = client.post(
            f"{CART_PATH}/session", headers={"X-CSRF-Token": csrf}
        )
        assert sess_res.status_code == 200
        assert GUEST_COOKIE in client.cookies

        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        add_own_as_guest = client.put(
            f"{CART_PATH}/items",
            json={
                "expected_revision": 0,
                "product_id": str(prod_a),
                "variant_id": str(var_a),
                "unit_id": str(unit_a),
                "quantity": "1",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert add_own_as_guest.status_code == 200

        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": email_a, "password": password},
            headers={"X-CSRF-Token": csrf},
        )
        assert login_res.status_code == 200
        assert login_res.json()["user_data"]["store_id"] == str(store_a)

        cart_after_login = client.get(CART_PATH)
        assert cart_after_login.status_code == 200
        store_ids = [s["store_id"] for s in cart_after_login.json()["stores"]]
        assert str(store_a) not in store_ids
        assert str(store_b) in store_ids
