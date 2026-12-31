"""Durable cart intent, guest carryover and authority/price isolation on PostgreSQL."""

# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
import asyncio
from threading import Event
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_catalog import seeded
from verification.test_offers import price_offer, confirmation
from api.modules.commerce import service as s, schemas, http, checkout
from api.modules.commerce.models import Cart, CheckoutReview
from api.modules.conversations.models import NegotiationSession
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.offers import service as offers
from api.modules.offers.models import Agreement
from api.infrastructure.identity import sessions, guests
from api.infrastructure.identity.models import (
    IdentityCart,
    BrowserSession,
    RefreshCredential,
)
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.user_model import User
from api.v1.app.user.models.anonymous_user import AnonymousSession, GUEST_COOKIE
from api.v1.app.store.models.store_model import Store
from api.v1.database import db as database
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def buyer_cart(chat):
    guest = uuid4()
    yield chat, guest
    with chat[0].begin() as db:
        from sqlalchemy import select

        sessions_for_buyer = select(BrowserSession.id).where(
            BrowserSession.user_id == chat[2]
        )
        db.execute(
            delete(RefreshCredential).where(
                RefreshCredential.session_id.in_(sessions_for_buyer)
            )
        )
        db.execute(delete(BrowserSession).where(BrowserSession.user_id == chat[2]))
        from verification.receipt_cleanup import clear_receipt_work
        clear_receipt_work(db, [chat[2]])
        db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == chat[2]))
        db.execute(delete(Cart).where(Cart.owner_id.in_([chat[2], guest])))
        db.execute(
            delete(IdentityCart).where(IdentityCart.owner_id.in_([chat[2], guest]))
        )
        db.execute(delete(AnonymousSession).where(AnonymousSession.id == guest))


def body(chat, **changes):
    with chat[0]() as db:
        neg = db.get(NegotiationSession, chat[5])
        return schemas.PutItem(
            **(
                {
                    "expected_revision": 0,
                    "product_id": neg.product_id,
                    "variant_id": neg.variant_id,
                    "unit_id": neg.unit_id,
                    "quantity": "1",
                }
                | changes
            )
        )


def test_cart_is_durable_grouped_absolute_and_does_not_reserve_stock(buyer_cart):
    chat, _ = buyer_cart
    value = body(chat, quantity="1.5")
    with chat[0].begin() as db:
        first = s.put_item(db, chat[2], value)
    with chat[0].begin() as db:
        again = s.put_item(db, chat[2], value)
        assert again == first and first["revision"] == 1
        assert not first["stock_secured"] and not first["creates_order"]
        assert first["stores"][0]["store_id"] == str(chat[3])
        assert first["stores"][0]["items"][0]["quantity"] == "1.5"
        assert db.get(CatalogVariant, value.variant_id).reserved_base == 0
    with pytest.raises(HTTPException, match="409"):
        with chat[0].begin() as db:
            s.put_item(db, chat[2], body(chat, quantity="2"))


def test_private_pricing_owner_and_supplied_totals_are_rejected(buyer_cart):
    chat, _ = buyer_cart
    for key in ["total_minor", "private_minimum_minor", "owner_id", "store_id"]:
        with pytest.raises(ValidationError):
            schemas.PutItem(**(body(chat).model_dump() | {key: 1}))
    with chat[0].begin() as db:
        result = s.put_item(db, chat[2], body(chat))
        assert "private_minimum" not in str(result) and "policy_token" not in str(
            result
        )
        assert s.view(db, uuid4())["stores"] == []


def test_parallel_absolute_updates_cannot_overwrite_each_other(buyer_cart):
    chat, _ = buyer_cart

    def update(qty):
        try:
            with chat[0].begin() as db:
                s.put_item(db, chat[2], body(chat, quantity=qty))
            return True
        except HTTPException:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, ["1", "2"])) == [False, True]


def test_guest_claim_adds_exact_quantities_once_and_revokes_old_cookie(buyer_cart):
    chat, guest = buyer_cart
    token = "synthetic-cart-guest-" + str(guest)
    with chat[0].begin() as db:
        db.add(
            AnonymousSession(
                id=guest,
                token_hash=sessions.digest(token),
                expires_at=utcnow() + timedelta(days=1),
            )
        )
        s.put_item(db, guest, body(chat, quantity="1.5"))
        s.put_item(db, chat[2], body(chat, quantity="2"))
    with chat[0].begin() as db:
        guests.claim(db, token, chat[2])
    with chat[0].begin() as db:
        assert db.get(Cart, guest) is None
        assert s.view(db, chat[2])["stores"][0]["items"][0]["quantity"] == "3.5"
        assert db.get(AnonymousSession, guest).linked_user_id == chat[2]
    with pytest.raises(sessions.InvalidSession):
        with chat[0].begin() as db:
            guests.claim(db, token, chat[2])


def test_agreement_price_is_kept_after_catalog_repricing_and_wrong_owner_rejected(
    buyer_cart,
):
    chat, guest = buyer_cart
    with chat[0].begin() as db:
        user = db.get(User, chat[2])
        offer, _ = price_offer(db, chat[2], chat[5])
        agreement = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
    value = body(chat, agreement_id=agreement["id"])
    with pytest.raises(HTTPException):
        with chat[0].begin() as db:
            s.put_item(db, guest, value)
    with chat[0].begin() as db:
        product = db.get(CatalogProduct, value.product_id)
        product.asking_price_minor = 200000
        product.name = "Renamed since the accepted deal"
        result = s.put_item(db, chat[2], value)
        item = result["stores"][0]["items"][0]
        assert item["total_minor"] == agreement["total_minor"]
        assert item["product_name"] == agreement["terms"]["product_name"]
        assert item["variant_name"] == agreement["terms"]["variant_name"]
        assert item["unit_name"] == agreement["terms"]["unit_name"]
    with pytest.raises(HTTPException):
        with chat[0].begin() as db:
            s.put_item(
                db,
                chat[2],
                body(
                    chat,
                    agreement_id=agreement["id"],
                    quantity="2",
                    expected_revision=1,
                ),
            )


def test_cart_marks_missing_stock_for_review_and_remove_is_idempotent(buyer_cart):
    chat, _ = buyer_cart
    value = body(chat)
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], value)
        db.get(CatalogVariant, value.variant_id).on_hand_base = 0
    with chat[0].begin() as db:
        item = s.view(db, chat[2])["stores"][0]["items"][0]
        assert item["availability"] == "unavailable" and item["total_minor"] is None
        removed = s.remove_item(db, chat[2], UUID(item["key"]), cart["revision"])
        assert removed["stores"] == []
        assert s.remove_item(db, chat[2], UUID(item["key"]), 0) == removed


def test_multi_store_groups_keep_independent_selections(buyer_cart):
    chat, _ = buyer_cart
    product, variant, unit = seeded((chat[0], chat[1], chat[3]))
    store = uuid4()
    second_merchant = uuid4()
    try:
        with chat[0].begin() as db:
            from api.v1.app.enums.enums import RoleType

            db.add(
                User(
                    id=second_merchant,
                    email=f"second-merchant-{second_merchant.hex[:10]}@example.test",
                    first_name="Second",
                    last_name="Merchant",
                    role=RoleType.MERCHANT,
                    email_verified=True,
                    is_active=True,
                )
            )
            db.flush()
            db.add(
                Store(
                    id=store,
                    owner_id=second_merchant,
                    store_name="Another synthetic store",
                    location="Lagos",
                    address="Synthetic",
                )
            )
            db.flush()
            db.get(CatalogProduct, product).store_id = store
            s.put_item(db, chat[2], body(chat))
            cart = s.put_item(
                db,
                chat[2],
                schemas.PutItem(
                    expected_revision=1,
                    product_id=product,
                    variant_id=variant,
                    unit_id=unit,
                    quantity="1",
                ),
            )
            review = checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
            assert len(review["snapshot"]["items"]) == 1
            assert s.view(db, chat[2]) == cart
            assert len(cart["stores"]) == 2
            assert {group["store_id"] for group in cart["stores"]} == {
                str(store),
                str(chat[3]),
            }
    finally:
        with chat[0].begin() as db:
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == chat[2]))
            db.execute(delete(CatalogProduct).where(CatalogProduct.id == product))
            from sqlalchemy import select
            from api.infrastructure.jobs.models import (
                OutboxEvent,
                InboxReceipt,
                WorkReplayAudit,
            )
            from api.modules.search.models import SearchState

            events = select(OutboxEvent.id).where(
                OutboxEvent.refs["product_id"].astext == str(product)
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(SearchState).where(SearchState.product_id == product))
            db.execute(delete(Store).where(Store.id == store))
            db.execute(delete(User).where(User.id == second_merchant))


def test_http_requires_cookie_and_csrf_and_groups_by_server_store(buyer_cart):
    chat, _ = buyer_cart
    app = FastAPI()
    app.include_router(http.router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def db_session():
        with chat[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = db_session
    with chat[0].begin() as db:
        pair = sessions.create(db, db.get(User, chat[2]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get("/api/v1/commerce/cart").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        value = body(chat).model_dump(mode="json")
        assert client.put("/api/v1/commerce/cart/items", json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        result = client.put(
            "/api/v1/commerce/cart/items", json=value, headers={"X-CSRF-Token": csrf}
        )
        assert result.status_code == 200
        assert "no-store" in result.headers["cache-control"]
        assert result.json()["stores"][0]["store_id"] == str(chat[3])
        command = checkout_body(result.json(), chat[3]).model_dump(mode="json")
        target = "/api/v1/commerce/cart/checkouts"
        assert client.post(target, json=command).status_code == 403
        review = client.post(target, json=command, headers={"X-CSRF-Token": csrf})
        assert review.status_code == 201
        assert "no-store" in review.headers["cache-control"]
        assert client.get(target + "/" + review.json()["id"]).json() == review.json()
        validation = target + "/" + review.json()["id"] + "/validate"
        assert client.post(validation).status_code == 403
        checked = client.post(validation, headers={"X-CSRF-Token": csrf})
        assert checked.status_code == 200 and checked.json()["status"] == "current"
        assert "no-store" in checked.headers["cache-control"]
        assert not checked.json()["payment_ready"]

        assert (
            client.post(
                target,
                content="x" * 65537,
                headers={"X-CSRF-Token": csrf, "Content-Type": "application/json"},
            ).status_code
            == 413
        )


def test_add_agreement_derives_selection_and_rejects_other_buyers(buyer_cart):
    chat, guest = buyer_cart
    with chat[0].begin() as db:
        user = db.get(User, chat[2])
        offer, _ = price_offer(db, chat[2], chat[5])
        agreement = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
        agreement_id = UUID(str(agreement["id"]))
    with pytest.raises(HTTPException) as error:
        with chat[0].begin() as db:
            s.add_agreement(db, guest, agreement_id, 0)
    assert error.value.status_code == 404
    with chat[0].begin() as db:
        result = s.add_agreement(db, chat[2], agreement_id, 0)
        item = result["stores"][0]["items"][0]
        assert item["quantity"] == "1"
        assert item["total_minor"] == agreement["total_minor"]
        assert item["agreement_id"] == str(agreement_id)
    with chat[0].begin() as db:
        assert s.add_agreement(db, chat[2], agreement_id, 0) == result


def checkout_body(cart, store_id, **changes):
    group = next(g for g in cart["stores"] if g["store_id"] == str(store_id))
    return schemas.PrepareCheckout(
        **(
            {
                "client_id": uuid4(),
                "store_id": store_id,
                "expected_revision": cart["revision"],
                "expected_totals": {i["key"]: i["total_minor"] for i in group["items"]},
            }
            | changes
        )
    )


def test_checkout_snapshot_is_immutable_and_replay_survives_cart_changes(buyer_cart):
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy import update

    chat, _ = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        command = checkout_body(cart, chat[3])
        review = checkout.prepare(db, chat[2], command)
        assert (
            review["snapshot"]["merchandise_subtotal_minor"]
            == cart["stores"][0]["items"][0]["total_minor"]
        )
        assert review["snapshot"]["payable_total_minor"] is None
        assert review["snapshot"]["fulfilment_fee_minor"] is None
        assert not any(
            review[k] for k in ("creates_order", "stock_secured", "payment_ready")
        )
        assert s.view(db, chat[2]) == cart
    with chat[0].begin() as db:
        s.remove_item(db, chat[2], UUID(cart["stores"][0]["items"][0]["key"]), 1)
        assert checkout.prepare(db, chat[2], command) == review
        assert checkout.read(db, chat[2], UUID(review["id"])) == review
        assert db.get(CatalogVariant, body(chat).variant_id).reserved_base == 0
    with pytest.raises(DBAPIError):
        with chat[0].begin() as db:
            db.execute(
                update(CheckoutReview)
                .where(CheckoutReview.id == UUID(review["id"]))
                .values(snapshot={})
            )
    with pytest.raises(HTTPException) as error:
        with chat[0].begin() as db:
            checkout.prepare(
                db, chat[2], command.model_copy(update={"expected_revision": 99})
            )
    assert error.value.status_code == 409


def test_checkout_rejects_changed_prices_revisions_and_guests(buyer_cart):
    chat, guest = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        command = checkout_body(cart, chat[3])
        db.get(CatalogProduct, body(chat).product_id).asking_price_minor = 200000
    for ident, value in (
        (chat[2], command),
        (guest, command),
        (chat[2], command.model_copy(update={"expected_revision": 0})),
    ):
        with pytest.raises(HTTPException):
            with chat[0].begin() as db:
                checkout.prepare(db, ident, value)
    with chat[0].begin() as db:
        assert db.query(CheckoutReview).filter_by(buyer_id=chat[2]).count() == 0


def test_checkout_agreement_preserves_price_but_checks_combined_stock(buyer_cart):
    chat, _ = buyer_cart
    with chat[0].begin() as db:
        user = db.get(User, chat[2])
        offer, _ = price_offer(db, chat[2], chat[5])
        agreement = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
        cart = s.add_agreement(db, chat[2], UUID(str(agreement["id"])), 0)
        db.get(CatalogProduct, body(chat).product_id).asking_price_minor = 200000
        result = checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
        assert result["snapshot"]["items"][0]["total_minor"] == agreement["total_minor"]
        assert (
            result["expires_at"]
            <= db.get(Agreement, UUID(str(agreement["id"]))).expires_at
        )
        cart = s.put_item(db, chat[2], body(chat, expected_revision=1))
        db.get(CatalogVariant, body(chat).variant_id).on_hand_base = Decimal("1.5")
    with pytest.raises(HTTPException, match="409"):
        with chat[0].begin() as db:
            checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))


def test_checkout_read_is_private_and_expired_review_never_authorizes_payment(
    buyer_cart, monkeypatch
):
    from api.modules.commerce import checkout as module

    chat, _ = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        review = checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
    with pytest.raises(HTTPException) as error:
        with chat[0].begin() as db:
            checkout.read(db, chat[1], UUID(review["id"]))
    assert error.value.status_code == 404
    monkeypatch.setattr(
        module, "utcnow", lambda: review["expires_at"] + timedelta(seconds=1)
    )
    with chat[0].begin() as db:
        expired = checkout.read(db, chat[2], UUID(review["id"]))
        assert expired["status"] == "expired" and not expired["payment_ready"]
        assert expired["snapshot"] == review["snapshot"]


def test_parallel_checkout_commands_return_the_same_snapshot(buyer_cart):
    chat, _ = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
    command = checkout_body(cart, chat[3])

    def run():
        with chat[0].begin() as db:
            return checkout.prepare(db, chat[2], command)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert results[0] == results[1]
    with chat[0]() as db:
        assert db.query(CheckoutReview).filter_by(buyer_id=chat[2]).count() == 1
        assert s.view(db, chat[2]) == cart


def test_checkout_limits_new_reviews_but_allows_existing_replay(
    buyer_cart, monkeypatch
):
    chat, _ = buyer_cart
    monkeypatch.setattr(settings, "CHECKOUT_REVIEW_MAX_ACTIVE", 1)
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        command = checkout_body(cart, chat[3])
        first = checkout.prepare(db, chat[2], command)
    with pytest.raises(HTTPException) as error:
        with chat[0].begin() as db:
            checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
    assert error.value.status_code == 429
    assert int(error.value.headers["Retry-After"]) > 0
    with chat[0].begin() as db:
        assert checkout.prepare(db, chat[2], command) == first


@pytest.mark.parametrize(
    "change", ["price", "stock", "cart", "store", "fulfilment", "minimum", "increment"]
)
def test_revalidation_detects_live_changes_without_rewriting_review(buyer_cart, change):
    from api.modules.commerce.models import FulfilmentSettings
    from api.modules.commerce.fulfilment import defaults
    from api.v1.app.store.models.store_model import Store

    chat, _ = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        review = checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
        if change == "price":
            db.get(CatalogProduct, body(chat).product_id).asking_price_minor += 100
        elif change == "stock":
            db.get(CatalogVariant, body(chat).variant_id).on_hand_base = Decimal("0")
        elif change == "cart":
            s.remove_item(
                db,
                chat[2],
                UUID(cart["stores"][0]["items"][0]["key"]),
                cart["revision"],
            )
        elif change == "store":
            db.get(Store, chat[3]).accepting_orders = False
        elif change in {"minimum", "increment"}:
            unit = db.get(CatalogUnit, body(chat).unit_id)
            if change == "minimum":
                unit.minimum_quantity = Decimal("2")
            else:
                unit.increment = Decimal("2")
        else:
            # An unresolved selection remains unresolved when settings change;
            # it must never be inferred as a newly enabled/confirmed method.
            db.add(FulfilmentSettings(store_id=chat[3], revision=1, config=defaults()))
    with chat[0].begin() as db:
        checked = checkout.revalidate(db, chat[2], UUID(review["id"]))
        assert checked["status"] == ("current" if change == "fulfilment" else "changed")
        assert not any(
            checked[k] for k in ("payment_ready", "creates_order", "stock_secured")
        )
        assert checkout.read(db, chat[2], UUID(review["id"])) == review
        assert db.query(CheckoutReview).filter_by(buyer_id=chat[2]).count() == 1
        assert db.get(CatalogVariant, body(chat).variant_id).reserved_base == 0


def test_revalidation_is_private_expires_and_never_confirms_unknown_terms(
    buyer_cart, monkeypatch
):
    chat, guest = buyer_cart
    with chat[0].begin() as db:
        cart = s.put_item(db, chat[2], body(chat))
        review = checkout.prepare(db, chat[2], checkout_body(cart, chat[3]))
        checked = checkout.revalidate(db, chat[2], UUID(review["id"]))
        assert checked["status"] == "current"
        assert set(checked["outstanding"]) == {
            "fulfilment_confirmation",
            "financial_allocation",
            "payment_integration",
        }
        assert s.view(db, chat[2]) == cart
    for actor, status in ((chat[1], 404), (guest, 403)):
        with pytest.raises(HTTPException) as error:
            with chat[0].begin() as db:
                checkout.revalidate(db, actor, UUID(review["id"]))
        assert error.value.status_code == status
    monkeypatch.setattr(
        checkout, "utcnow", lambda: review["expires_at"] + timedelta(seconds=1)
    )
    with chat[0].begin() as db:
        assert (
            checkout.revalidate(db, chat[2], UUID(review["id"]))["status"] == "expired"
        )


def test_listed_cart_uses_current_catalog_names_without_rewriting_intent(buyer_cart):
    chat, _ = buyer_cart
    selection = body(chat)
    with chat[0].begin() as db:
        original = s.put_item(db, chat[2], selection)
        saved = list(db.get(Cart, chat[2]).items)
        db.get(CatalogProduct, selection.product_id).name = "Updated product"
        db.get(CatalogVariant, selection.variant_id).attributes = {
            "grade": "Updated grade"
        }
        db.get(CatalogUnit, selection.unit_id).name = "Updated selling unit"
        db.get(Store, chat[3]).store_name = "Updated store"
    with chat[0].begin() as db:
        current = s.view(db, chat[2])
        group = current["stores"][0]
        item = group["items"][0]
        assert group["store_name"] == item["store_name"] == "Updated store"
        assert item["product_name"] == "Updated product"
        assert item["variant_name"] == "Updated grade"
        assert item["unit_name"] == "Updated selling unit"
        assert current["revision"] == original["revision"]
        assert db.get(Cart, chat[2]).items == saved
        review = checkout.prepare(db, chat[2], checkout_body(current, chat[3]))
        assert review["snapshot"]["items"][0]["product_name"] == item["product_name"]
        assert review["snapshot"]["store_name"] == group["store_name"]


@pytest.mark.parametrize("authenticated", [False, True])
def test_contended_cart_ownership_does_not_block_other_requests(
    buyer_cart, authenticated
):
    """A response must be able to release its lock while a second request waits."""
    chat, guest = buyer_cart
    token = "synthetic-cart-contention-" + str(guest)
    with chat[0].begin() as db:
        if authenticated:
            pair = sessions.create(db, db.get(User, chat[2]), settings)
            cookie = sessions.cookie_names(settings)["access"] + "=" + pair.access
        else:
            db.add(
                AnonymousSession(
                    id=guest,
                    token_hash=sessions.digest(token),
                    expires_at=utcnow() + timedelta(days=1),
                )
            )
            cookie = GUEST_COOKIE + "=" + token
    ready, release = Event(), Event()

    def earlier_request():
        with chat[0].begin() as db:
            model, ident = (
                (User, chat[2]) if authenticated else (AnonymousSession, guest)
            )
            db.scalar(select(model).where(model.id == ident).with_for_update())
            ready.set()
            # Backstop prevents a regression from hanging the verification suite.
            return release.wait(2)

    async def waiting_request():
        request = Request(
            {"type": "http", "method": "GET", "headers": [(b"cookie", cookie.encode())]}
        )
        # Represents unrelated response cleanup on the same ASGI event loop.
        asyncio.get_running_loop().call_later(0.05, release.set)
        with chat[0]() as db:
            return await http.owner(request, db)

    with ThreadPoolExecutor(max_workers=1) as pool:
        lock = pool.submit(earlier_request)
        assert ready.wait(2)
        try:
            assert asyncio.run(waiting_request()) == (
                chat[2] if authenticated else guest
            )
            assert lock.result(timeout=3), (
                "Ownership wait blocked ASGI response cleanup"
            )
        finally:
            release.set()
