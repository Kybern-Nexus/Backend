"""Focused database migration checks; run against the isolated backend_verify DB."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from api.v1.database import db as database, transactions
from api.v1.app.user.models import anonymous_user
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.models.product_model import Product
from api.v1.app.cart.models.order_model import Order
from api.v1.app.cart.models.negotiation_model import Negotiation, NegotiationBid
from api.v1.app.cart.managers.order_manager import OrderManager
from api.v1.app.cart.managers.negotiation_manager import NegotiationManager
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.notifications.notification_manager import NotificationManager
from api.v1.app.payment.models.transaction_model import Transaction
from api.v1.app.payment.models.wallet_model import Wallet, WalletTransaction
from api.v1.app.payment.managers.payment_manager import PaymentManager
from api.v1.app.payment.managers.wallet_manager import WalletManager
from api.v1.app.enums.enums import (
    RoleType,
    TransactionStatus,
    PaymentStatus,
    OrderStatus,
)
from api.v1.utils.paystack import PaystackService


def run(awaitable):
    return asyncio.run(awaitable)


@pytest.fixture
def local(monkeypatch):
    if database.engine.url.database != "backend_verify":
        pytest.skip(
            "Use DB_NAME=backend_verify with a separately migrated local database."
        )
    connection = database.engine.connect()
    outer = connection.begin()
    factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
    monkeypatch.setattr(transactions, "SessionLocal", factory)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr(anonymous_user, "SessionLocal", factory)

    def dependency():
        with factory() as db:
            yield db

    app.dependency_overrides[database.get_db] = dependency
    with factory.begin() as db:
        seller = User(
            id=uuid4(),
            first_name="Seller",
            last_name="Local",
            email=f"{uuid4()}@example.com",
            role=RoleType.MERCHANT,
        )
        buyer = User(
            id=uuid4(),
            first_name="Buyer",
            last_name="Local",
            email=f"{uuid4()}@example.com",
            role=RoleType.BUYER,
        )
        stranger = User(
            id=uuid4(),
            first_name="Other",
            last_name="Local",
            email=f"{uuid4()}@example.com",
            role=RoleType.BUYER,
        )
        db.add_all([seller, buyer, stranger])
        db.flush()
        store = Store(
            id=uuid4(),
            owner_id=seller.id,
            store_name=str(uuid4()),
            location="Lagos",
            address="Local",
        )
        db.add(store)
        db.flush()
        product = Product(
            product_id=uuid4(),
            owner_id=seller.id,
            store_id=store.id,
            name="Local product",
            price=10000,
            stock=5,
            sku=str(uuid4())[:25],
            negotiable=True,
            least_accepted_price=8000,
            auto_counter_enabled=True,
        )
        db.add(product)
        db.flush()
        data = SimpleNamespace(
            factory=factory,
            seller=seller.id,
            buyer=buyer.id,
            stranger=stranger.id,
            product=product.product_id,
            store=store.id,
        )
    # Record only cart keys written by this test; never FLUSHDB or delete peers' keys.
    from api.v1.app.cart.managers.cart_manager import response as cart_redis
    from redis import Redis
    import os

    written_keys = set()
    original_set = cart_redis.set

    async def tracked_set(name, *args, **kwargs):
        written_keys.add(name)
        return await original_set(name, *args, **kwargs)

    monkeypatch.setattr(cart_redis, "set", tracked_set)
    try:
        yield data
    finally:
        if written_keys:
            with Redis.from_url(os.environ["REDIS_URL"]) as cleanup:
                cleanup.delete(*written_keys)
        app.dependency_overrides.clear()
        outer.rollback()
        connection.close()


def create_order(local):
    return run(
        OrderManager.create_order(
            {
                "user_id": local.buyer,
                "total_amount": 10000,
                "delivery_address": "Lagos",
                "payment_details": {},
                "payment_status": "successful",
                "items": [
                    {
                        "product_id": str(local.product),
                        "quantity": 1,
                        "seller_id": str(local.stranger),
                    }
                ],
            }
        )
    )["data"][0]


def verification(local, order, reference="local-payment"):
    return {
        "status": True,
        "data": {
            "status": "success",
            "reference": reference,
            "currency": "NGN",
            "amount": 1000000,
            "metadata": {"order_id": order["order_id"], "user_id": str(local.buyer)},
        },
    }


def test_order_lifecycle_and_ownership(local):
    order = create_order(local)
    assert order["seller_id"] == str(local.seller)
    assert order["payment_status"] == "pending"
    assert len(run(OrderManager.list_orders(local.buyer))["data"]) == 1
    with pytest.raises(HTTPException) as denied:
        run(OrderManager.get_order_details(order["order_id"], local.stranger))
    assert denied.value.status_code == 404
    result = run(
        OrderManager.cancel_order(
            order["order_id"], local.buyer, {"reason": "Changed my mind"}
        )
    )
    assert result["is_cancelled"] and result["order_status"] == "cancelled"
    run(OrderManager.delete_order(local.buyer, order["order_id"]))
    assert run(OrderManager.list_orders(local.buyer))["data"] == []


def test_negotiation_and_notification_ownership(local):
    result = run(
        NegotiationManager.create_negotiation(
            {
                "buyer_id": local.buyer,
                "product_id": local.product,
                "initial_offer": 5000,
            }
        )
    )
    assert result["status"] == "countered"
    negotiation_id = result["negotiation_id"]
    with local.factory() as db:
        assert db.query(NegotiationBid).count() == 2
    with pytest.raises(HTTPException) as denied:
        run(
            NegotiationManager.submit_bid(
                negotiation_id, {"sender_id": local.stranger, "offer_price": 9000}
            )
        )
    assert denied.value.status_code == 403
    accepted = run(
        NegotiationManager.submit_bid(
            negotiation_id, {"sender_id": local.buyer, "offer_price": 8000}
        )
    )
    assert accepted["status"] == "accepted"
    assert (
        run(NegotiationManager.get_user_negotiation_history(local.seller))["count"] == 1
    )
    assert (
        run(NegotiationManager.get_user_negotiation_history(local.stranger))["count"]
        == 0
    )
    notifications = run(NotificationManager.get_user_notifications(local.buyer))[
        "notifications"
    ]
    item = notifications[0]
    with pytest.raises(HTTPException) as denied:
        run(NotificationManager.mark_notification_as_read(item["id"], local.stranger))
    assert denied.value.status_code == 404
    marked = run(NotificationManager.mark_notification_as_read(item["id"], local.buyer))
    assert marked["data"][0]["read"]
    run(NotificationManager.delete_all_notifications(local.buyer))
    assert (
        run(NotificationManager.get_user_notifications(local.buyer))["notifications"]
        == []
    )


def test_negotiation_rolls_back_all_writes(local, monkeypatch):
    monkeypatch.setattr(
        NotificationManager,
        "create_notification",
        AsyncMock(side_effect=HTTPException(503, "forced notification failure")),
    )
    with pytest.raises(HTTPException):
        run(
            NegotiationManager.create_negotiation(
                {
                    "buyer_id": local.buyer,
                    "product_id": local.product,
                    "initial_offer": 8000,
                }
            )
        )
    with local.factory() as db:
        assert db.query(Negotiation).count() == 0
        assert db.query(NegotiationBid).count() == 0
        assert db.query(Notification).count() == 0


def test_payment_verification_and_settlement_are_idempotent(local, monkeypatch):
    order = create_order(local)
    result = verification(local, order)
    monkeypatch.setattr(
        PaystackService, "verify_payment", AsyncMock(return_value=result)
    )
    run(PaymentManager.verify("local-payment"))
    run(PaymentManager.verify("local-payment"))
    with local.factory() as db:
        assert db.query(Transaction).count() == 1
    run(PaymentManager.release_payment(order["order_id"], local.buyer))
    run(PaymentManager.verify("local-payment"))
    with pytest.raises(HTTPException):
        run(PaymentManager.release_payment(order["order_id"], local.buyer))
    with local.factory() as db:
        assert db.query(Wallet).one().balance == 10000
        assert db.query(WalletTransaction).count() == 1
        assert db.query(Transaction).one().status == TransactionStatus.released
        assert db.query(Order).one().order_status == OrderStatus.delivered


def test_mismatched_payment_never_changes_database(local, monkeypatch):
    order = create_order(local)
    result = verification(local, order)
    result["data"]["amount"] = 1
    monkeypatch.setattr(
        PaystackService, "verify_payment", AsyncMock(return_value=result)
    )
    with pytest.raises(HTTPException) as invalid:
        run(PaymentManager.verify("local-payment"))
    assert invalid.value.status_code == 400
    with local.factory() as db:
        assert db.query(Transaction).count() == 0
        assert db.query(Order).one().payment_status == PaymentStatus.pending


def test_settlement_failure_rolls_back_wallet_and_order(local, monkeypatch):
    order = create_order(local)
    monkeypatch.setattr(
        PaystackService,
        "verify_payment",
        AsyncMock(return_value=verification(local, order)),
    )
    run(PaymentManager.verify("local-payment"))
    original = WalletManager.credit_wallet

    async def fail_after_credit(*args, **kwargs):
        await original(*args, **kwargs)
        raise HTTPException(503, "forced failure after credit")

    monkeypatch.setattr(WalletManager, "credit_wallet", fail_after_credit)
    with pytest.raises(HTTPException):
        run(PaymentManager.release_payment(order["order_id"], local.buyer))
    with local.factory() as db:
        assert db.query(Wallet).count() == 0
        assert db.query(WalletTransaction).count() == 0
        assert db.query(Transaction).one().status == TransactionStatus.confirmed
        assert db.query(Order).one().order_status == OrderStatus.pending


def test_guest_carts_are_isolated_and_expire(local):
    with TestClient(app, headers={"Origin": "http://localhost:3000"}) as client:
        client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()[
            "csrf_token"
        ]
        assert client.get("/api/v1/cart").status_code == 401
        guest = client.post("/api/v1/auth/create")
        assert guest.status_code == 200
        assert "HttpOnly" in guest.headers["set-cookie"]
        first_id = guest.json()["user"]["id"]
        first_token = client.cookies.get("anonymous_session")
        item = {
            "user_id": first_id,
            "product_id": str(local.product),
            "product_name": "Local",
            "store_id": str(local.store),
            "store_name": "Local",
            "quantity": 1,
            "price": 10000,
            "seller_id": str(local.seller),
        }
        assert client.post("/api/v1/cart/add", json=item).status_code == 200
        assert len(client.get("/api/v1/cart").json()["items"]) == 1
        assert client.post("/api/v1/auth/create").status_code == 200
        assert client.cookies.get("anonymous_session") == first_token
        assert len(client.get("/api/v1/cart").json()["items"]) == 1
        client.cookies.clear()
        client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert client.post("/api/v1/auth/create").status_code == 200
        assert client.cookies.get("anonymous_session") != first_token
        assert client.get("/api/v1/cart").json()["items"] == []
        client.cookies.clear()
        client.cookies.set("anonymous_session", first_token)
        assert len(client.get("/api/v1/cart").json()["items"]) == 1
        client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()[
            "csrf_token"
        ]
        assert client.delete("/api/v1/cart/delete").status_code == 204
        with local.factory.begin() as db:
            session = (
                db.query(anonymous_user.AnonymousSession).filter_by(id=first_id).one()
            )
            assert session.token_hash != first_token
            session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        assert client.get("/api/v1/cart").status_code == 401
        client.cookies.clear()
        client.cookies.set("anonymous_session", "forged-token")
        assert client.get("/api/v1/cart").status_code == 401


def test_manual_finalization_commits_before_email(local, monkeypatch):
    sent = AsyncMock()
    monkeypatch.setattr(NotificationManager, "send_email_notification", sent)
    with local.factory.begin() as db:
        db.get(Product, local.product).auto_counter_enabled = False
    result = run(
        NegotiationManager.create_negotiation(
            {
                "buyer_id": local.buyer,
                "product_id": local.product,
                "initial_offer": 7000,
            }
        )
    )
    finalized = run(
        NegotiationManager.finalize_negotiation(
            result["negotiation_id"], str(local.seller)
        )
    )
    assert finalized["final_price"] == 7000
    assert sent.await_count == 2
    with local.factory() as db:
        assert db.query(Negotiation).one().finalized_price == 7000
        assert db.query(Notification).count() == 3


def test_checkout_passes_local_order_metadata(local, monkeypatch):
    from api.v1.app.cart.managers.checkout_manager import CheckoutManager
    from api.v1.app.cart.schemas.requests.checkout import CheckoutRequest

    initiate = AsyncMock(
        return_value=("https://checkout.example.com/local", "local-checkout")
    )
    monkeypatch.setattr(PaystackService, "initiate_payment", initiate)
    result = run(
        CheckoutManager.checkout(
            local.buyer,
            CheckoutRequest(
                email="buyer@example.com",
                delivery_address="Lagos",
                total_amount=10000,
                items=[{"product_id": str(local.product), "quantity": 1}],
            ),
        )
    )
    assert result.reference == "local-checkout"
    assert initiate.call_args.kwargs["metadata"]["user_id"] == str(local.buyer)
    with local.factory() as db:
        assert str(db.query(Order).one().order_id) == str(result.order_id)


def test_authenticated_cart_uses_local_user(local):
    from api.infrastructure.identity import sessions
    from api.v1.utils.config import settings

    with local.factory.begin() as db:
        user = db.get(User, local.buyer)
        user.email_verified = True
        pair = sessions.create(db, user, settings)
    with TestClient(app) as client:
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        result = client.get("/api/v1/cart")
        assert result.status_code == 200
        assert result.json() == {"items": []}
