"""Real database submission atomicity, replay, isolation and never-funded retention."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4, UUID
import copy
import json
import pytest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, delete, update, func
from sqlalchemy.exc import DBAPIError
from verification.test_marketplace_cart import (
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
    body,
    checkout_body,
)
from verification.test_fulfilment import pickup, command
from verification.test_catalog import seeded
from api.modules.commerce import (
    orders,
    checkout,
    service,
    schemas,
    fulfilment,
    retention,
    promotions,
)
from api.modules.commerce.promotion_schemas import UpdatePromotion
from api.modules.commerce.models import Cart, CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.financial_models import CheckoutFinancialTerms
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


@pytest.fixture
def prepared(request):
    ctx, _ = request.getfixturevalue("buyer_cart")
    with ctx[0].begin() as db:
        fulfilment.update(db, db.get(User, ctx[1]), pickup())
        saved = service.put_item(db, ctx[2], body(ctx))
        review = checkout.prepare(db, ctx[2], command(ctx, saved))
    yield ctx, saved, review
    with ctx[0].begin() as db:
        from verification.receipt_cleanup import clear_receipt_work
        clear_receipt_work(db, [ctx[2]])
        db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == ctx[2]))


def submit(ctx, review, client=None):
    with ctx[0].begin() as db:
        return orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=client or uuid4())
        )


def test_submission_is_durable_private_exact_and_replay_never_clears_new_cart(prepared):
    ctx, saved, review = prepared
    client = uuid4()
    result = submit(ctx, review, client)
    assert result["status"] == "unpaid" and result["reference"].startswith("MP-")
    assert result["snapshot"] == review["snapshot"]
    assert (
        result["payment_ready"]
        is result["stock_secured"]
        is result["fulfilment_authorized"]
        is False
    )
    assert result["snapshot"]["payable_total_minor"] is None
    assert "financial_terms" not in json.dumps(result, default=str)
    assert "commission_estimate" not in json.dumps(result, default=str)
    with ctx[0].begin() as db:
        cart = db.get(Cart, ctx[2])
        assert cart.items == [] and cart.revision == saved["revision"] + 1
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        row = db.get(CheckoutOrder, UUID(result["id"]))
        assert row.financial_terms["commission_locked_at"] is None
        assert row.financial_terms["provider_charges_minor"] is None
        service.put_item(
            db, ctx[2], body(ctx, expected_revision=cart.revision, quantity="2")
        )
    assert submit(ctx, review, client) == result
    assert submit(ctx, review) == result
    with ctx[0]() as db:
        assert db.get(Cart, ctx[2]).items[0]["quantity"] == "2"
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            orders.submit(db, ctx[2], uuid4(), orders.Submit(client_id=client))


def test_only_selected_store_is_removed_atomically(prepared):
    ctx, _, _ = prepared
    product, variant, unit = seeded((ctx[0], ctx[1], ctx[3]))
    extra = uuid4()
    second_merchant = uuid4()
    try:
        with ctx[0].begin() as db:
            from api.v1.app.enums.enums import RoleType

            db.add(
                User(
                    id=second_merchant,
                    email=f"second-order-merchant-{second_merchant.hex[:10]}@example.test",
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
                    id=extra,
                    owner_id=second_merchant,
                    store_name="Synthetic second order store " + str(extra),
                    location="Lagos",
                    address="Synthetic",
                )
            )
            db.flush()
            db.get(CatalogProduct, product).store_id = extra
            saved = service.put_item(
                db,
                ctx[2],
                schemas.PutItem(
                    expected_revision=1,
                    product_id=product,
                    variant_id=variant,
                    unit_id=unit,
                    quantity="1",
                ),
            )
            review = checkout.prepare(db, ctx[2], command(ctx, saved))
            before = copy.deepcopy(
                [i for i in db.get(Cart, ctx[2]).items if i["store_id"] == str(extra)]
            )
        submit(ctx, review)
        with ctx[0]() as db:
            assert db.get(Cart, ctx[2]).items == before
            assert service.view(db, ctx[2])["stores"][0]["store_id"] == str(extra)
    finally:
        with ctx[0].begin() as db:
            db.get(CatalogProduct, product).store_id = ctx[3]
            db.execute(delete(Store).where(Store.id == extra))
            db.execute(delete(User).where(User.id == second_merchant))


def test_parallel_submissions_have_one_order_and_one_cart_mutation(prepared):
    ctx, saved, review = prepared
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(ctx, review), range(2)))
    assert results[0]["id"] == results[1]["id"]
    with ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CheckoutOrder)
                .where(CheckoutOrder.buyer_id == ctx[2])
            )
            == 1
        )
        assert db.get(Cart, ctx[2]).revision == saved["revision"] + 1


def test_concurrent_cart_edit_and_submission_cannot_both_commit(prepared):
    ctx, saved, review = prepared

    def run(action):
        try:
            if action == "submit":
                submit(ctx, review)
            else:
                with ctx[0].begin() as db:
                    service.put_item(
                        db,
                        ctx[2],
                        body(ctx, expected_revision=saved["revision"], quantity="2"),
                    )
            return True
        except HTTPException:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, ["submit", "edit"])) == [False, True]


@pytest.mark.parametrize(
    "change", ["price", "stock", "store", "fulfilment", "cart", "expired", "suspended"]
)
def test_changed_authority_cannot_submit_or_remove_cart(prepared, change, monkeypatch):
    ctx, _, review = prepared
    with ctx[0].begin() as db:
        if change == "price":
            db.get(CatalogProduct, body(ctx).product_id).asking_price_minor += 100
        if change == "stock":
            db.get(CatalogVariant, body(ctx).variant_id).on_hand_base = 0
        if change == "store":
            db.get(Store, ctx[3]).accepting_orders = False
        if change == "fulfilment":
            fulfilment.update(
                db,
                db.get(User, ctx[1]),
                pickup(fee_minor=100).model_copy(update={"expected_revision": 1}),
            )
        if change == "cart":
            service.put_item(db, ctx[2], body(ctx, expected_revision=1, quantity="2"))
        if change == "suspended":
            db.get(User, ctx[2]).is_active = False
    if change == "expired":
        monkeypatch.setattr(orders, "utcnow", lambda: review["expires_at"])
    with pytest.raises(HTTPException):
        submit(ctx, review)
    with ctx[0]() as db:
        assert len(db.get(Cart, ctx[2]).items) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(CheckoutOrder)
                .where(CheckoutOrder.buyer_id == ctx[2])
            )
            == 0
        )


def test_unresolved_fulfilment_and_legacy_financial_provenance_block_submission(
    prepared,
):
    ctx, saved, _ = prepared
    with ctx[0].begin() as db:
        unresolved = checkout.prepare(db, ctx[2], checkout_body(saved, ctx[3]))
    with pytest.raises(HTTPException):
        submit(ctx, unresolved)
    with ctx[0].begin() as db:
        old = CheckoutReview(
            buyer_id=ctx[2],
            store_id=ctx[3],
            client_id=uuid4(),
            request=command(ctx, saved).model_dump(mode="json"),
            snapshot=copy.deepcopy(unresolved["snapshot"]),
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(minutes=5),
        )
        # A valid legacy review can lack the newer private financial record.
        old.snapshot = checkout.validate_selection(
            db, ctx[2], command(ctx, saved), db.get(Cart, ctx[2]), utcnow()
        )[0]
        db.add(old)
        db.flush()
        review = {"id": str(old.id)}
    with pytest.raises(HTTPException):
        submit(ctx, review)


def test_final_failure_rolls_back_order_and_cart_together(prepared, monkeypatch):
    ctx, saved, review = prepared

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic post-write failure")

    monkeypatch.setattr(orders, "output", fail)
    with pytest.raises(RuntimeError):
        submit(ctx, review)
    with ctx[0]() as db:
        assert db.get(Cart, ctx[2]).revision == saved["revision"]
        assert len(db.get(Cart, ctx[2]).items) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(CheckoutOrder)
                .where(CheckoutOrder.buyer_id == ctx[2])
            )
            == 0
        )


def test_database_terms_are_immutable_cancel_is_idempotent_and_cannot_revive(prepared):
    ctx, _, review = prepared
    result = submit(ctx, review)
    ident = UUID(result["id"])
    for changes in [
        {"snapshot": {}},
        {"financial_terms": {}},
        {"buyer_id": ctx[1]},
        {"reference": "tampered"},
    ]:
        with pytest.raises(DBAPIError):
            with ctx[0].begin() as db:
                db.execute(
                    update(CheckoutOrder)
                    .where(CheckoutOrder.id == ident)
                    .values(**changes)
                )
    with ctx[0].begin() as db:
        assert orders.cancel(db, ctx[2], ident)["status"] == "cancelled"
        assert orders.cancel(db, ctx[2], ident)["status"] == "cancelled"
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            db.execute(
                update(CheckoutOrder)
                .where(CheckoutOrder.id == ident)
                .values(status="unpaid")
            )
    with ctx[0]() as db:
        assert db.get(CatalogVariant, body(ctx).variant_id).reserved_base == 0
        assert db.get(Cart, ctx[2]).items == []


def test_expiry_filters_private_download_data_and_paginated_search(
    prepared, monkeypatch
):
    ctx, _, review = prepared
    result = submit(ctx, review)
    with ctx[0]() as db:
        assert (
            orders.listing(db, ctx[2], state="unpaid", query="Synthetic")["total"] == 1
        )
        assert orders.listing(db, ctx[1])["total"] == 0
        with pytest.raises(HTTPException):
            orders.read(db, ctx[1], UUID(result["id"]))
    monkeypatch.setattr(orders, "utcnow", lambda: review["expires_at"])
    with ctx[0].begin() as db:
        assert orders.read(db, ctx[2], UUID(result["id"]))["status"] == "expired"
        assert orders.listing(db, ctx[2], state="expired")["total"] == 1
        assert orders.listing(db, ctx[2], state="unpaid")["total"] == 0
        assert orders.cancel(db, ctx[2], UUID(result["id"]))["status"] == "expired"
        assert orders.listing(db, ctx[2], query="%")["total"] == 0


def test_retention_preview_bounded_cleanup_preserves_active_cart_and_recent_order(
    prepared, monkeypatch
):
    ctx, _, review = prepared
    old = submit(ctx, review)
    future = review["expires_at"] + timedelta(days=31)
    monkeypatch.setattr(checkout, "utcnow", lambda: future)
    monkeypatch.setattr(orders, "utcnow", lambda: future)
    with ctx[0].begin() as db:
        saved = service.put_item(db, ctx[2], body(ctx, expected_revision=2))
        fresh = checkout.prepare(db, ctx[2], command(ctx, saved))
    active = submit(ctx, fresh)
    with ctx[0].begin() as db:
        service.put_item(db, ctx[2], body(ctx, expected_revision=4, quantity="2"))
        preview = retention.cleanup(db, now=future, limit=1)
        assert preview["unpaid_orders"] == 1 and preview["reviews"] == 1
        assert db.get(CheckoutOrder, UUID(old["id"])) is not None
    with ctx[0].begin() as db:
        result = retention.cleanup(db, now=future, limit=1, dry_run=False)
        assert result["unpaid_orders"] == 1 and result["reviews"] == 1
    with ctx[0]() as db:
        assert db.get(CheckoutOrder, UUID(old["id"])) is None
        assert db.get(CheckoutFinancialTerms, UUID(review["id"])) is None
        assert db.get(CheckoutOrder, UUID(active["id"])) is not None
        assert db.get(CheckoutReview, UUID(fresh["id"])) is not None
        assert db.get(Cart, ctx[2]).items[0]["quantity"] == "2"
    with pytest.raises(ValueError):
        retention.cleanup(None, limit=1001)


def test_real_cookie_csrf_owner_checks_and_payload_injection(prepared):
    from api.modules.commerce.orders_http import router
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity import sessions
    from api.v1.database import db as database
    from api.v1.utils.config import settings

    ctx, _, review = prepared
    app = FastAPI()
    app.include_router(router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def dependency():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = dependency
    with ctx[0].begin() as db:
        pair = sessions.create(db, db.get(User, ctx[2]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        target = "/api/v1/commerce/cart/checkouts/" + review["id"] + "/submit"
        assert client.get("/api/v1/commerce/orders").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        value = {"client_id": str(uuid4())}
        assert client.post(target, json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        for key in [
            "buyer_id",
            "snapshot",
            "payment_ready",
            "provider_charges_minor",
            "status",
        ]:
            assert (
                client.post(
                    target, json={**value, key: True}, headers=headers
                ).status_code
                == 422
            )
        response = client.post(target, json=value, headers=headers)
        assert (
            response.status_code == 201
            and "no-store" in response.headers["cache-control"]
        )
        data = response.json()
        url = "/api/v1/commerce/orders/" + data["id"]
        assert client.get(url).json()["payment_status"] == "unavailable"
        assert client.post(url + "/validate").status_code == 403
        assert (
            client.post(url + "/validate", headers=headers).json()["status"]
            == "current"
        )
        assert client.post(url + "/payment", json=value).status_code == 403
        assert (
            client.post(
                url + "/payment", json={**value, "quote": {}}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(url + "/payment", json=value, headers=headers).status_code
            == 503
        )
        assert client.get(url).json()["payment_status"] == "unavailable"
        assert client.post(url + "/cancel").status_code == 403
        assert (
            client.post(url + "/cancel", headers=headers).json()["status"]
            == "cancelled"
        )


def test_promotion_terms_transfer_without_locking_commission_or_guessing_provider_fees(
    prepared,
):
    ctx, saved, _ = prepared
    with ctx[0].begin() as db:
        config = promotions.update(
            db,
            db.get(User, ctx[1]),
            UpdatePromotion(expected_revision=0, enabled=True, discount_minor=10000),
        )
        review = checkout.prepare(
            db,
            ctx[2],
            command(ctx, saved).model_copy(
                update={
                    "apply_promotion": True,
                    "expected_promotion_revision": config["revision"],
                    "expected_discount_minor": 10000,
                }
            ),
        )
    result = submit(ctx, review)
    assert result["snapshot"]["promotion"]["discount_minor"] == 10000
    with ctx[0]() as db:
        terms = db.get(CheckoutOrder, UUID(result["id"])).financial_terms
        assert terms["promotion_status"] == "review_only_pending_fees"
        assert terms["commission_locked_at"] is None
        assert terms["payable_total_minor"] is None
        assert terms["items"][0]["commission_basis_minor"] == 100000
        assert terms["items"][0]["paid_merchandise_minor"] == 90000


def test_order_history_pagination_does_not_leak_another_buyers_rows(prepared):
    ctx, _, review = prepared
    first = submit(ctx, review)
    with ctx[0].begin() as db:
        source = db.get(CheckoutOrder, UUID(first["id"]))
        original = db.get(CheckoutReview, UUID(review["id"]))
        for n in range(22):
            fresh = CheckoutReview(
                buyer_id=ctx[2],
                store_id=ctx[3],
                client_id=uuid4(),
                request=original.request,
                snapshot=original.snapshot,
                created_at=original.created_at,
                expires_at=original.expires_at,
            )
            db.add(fresh)
            db.flush()
            db.add(
                CheckoutOrder(
                    buyer_id=ctx[2],
                    store_id=ctx[3],
                    review_id=fresh.id,
                    client_id=uuid4(),
                    reference="MP-SYNTHETIC-" + str(n),
                    snapshot=source.snapshot,
                    financial_terms=source.financial_terms,
                    created_at=source.created_at,
                    expires_at=source.expires_at,
                )
            )
        db.flush()
        one = orders.listing(db, ctx[2])
        two = orders.listing(db, ctx[2], page=2)
        assert one["total"] == two["total"] == 23
        assert len(one["items"]) == 20 and len(two["items"]) == 3
        assert not (
            {item["id"] for item in one["items"]}
            & {item["id"] for item in two["items"]}
        )
        assert orders.listing(db, ctx[1])["total"] == 0


def test_simultaneous_retention_sweeps_skip_locked_rows_and_do_not_double_delete(
    prepared,
):
    ctx, _, review = prepared
    submit(ctx, review)
    future = review["expires_at"] + timedelta(days=31)

    def sweep(_):
        with ctx[0].begin() as db:
            return retention.cleanup(db, now=future, dry_run=False, limit=1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sweep, range(2)))
    assert sum(r["unpaid_orders"] for r in results) == 1
    assert sum(r["reviews"] for r in results) == 1


def test_unpaid_order_revalidation_uses_frozen_selection_not_remaining_cart(prepared):
    ctx, _, review = prepared
    order = submit(ctx, review)
    ident = UUID(order["id"])
    with ctx[0].begin() as db:
        assert orders.validate(db, ctx[2], ident)["status"] == "current"
        service.put_item(db, ctx[2], body(ctx, expected_revision=2, quantity="2"))
    with ctx[0].begin() as db:
        assert orders.validate(db, ctx[2], ident)["status"] == "current"
        db.get(CatalogProduct, body(ctx).product_id).asking_price_minor += 100
    with ctx[0].begin() as db:
        assert orders.validate(db, ctx[2], ident)["status"] == "changed"
        assert orders.read(db, ctx[2], ident)["snapshot"] == order["snapshot"]
        assert db.get(Cart, ctx[2]).items[0]["quantity"] == "2"
        orders.cancel(db, ctx[2], ident)
        assert orders.validate(db, ctx[2], ident)["status"] == "cancelled"
