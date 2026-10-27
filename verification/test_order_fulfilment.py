"""Paid scope, original promises and seller activity never infer verified receipt."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4
import pytest
from pydantic import ValidationError
from fastapi import HTTPException
from sqlalchemy import select, func, update
from sqlalchemy.exc import DBAPIError
from verification.test_commerce_ledger import (
    funded as funded,
    scenario as scenario,
    prepared as prepared,
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
    body,
    begin,
    evidence,
    observe,
)
from api.modules.commerce import (
    shipments,
    orders,
    fulfilment,
    service,
    checkout,
    ledger,
)
from api.modules.commerce.shipment_models import (
    OrderFulfilment,
    FulfilmentItem,
    FulfilmentEvent,
)
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.payment_models import PaymentReceipt, PaymentAttempt
from api.modules.catalog.models import CatalogVariant
from api.v1.app.user.models.user_model import User
from api.infrastructure.jobs.models import utcnow


def packing(**changes):
    return shipments.Packing(
        **(
            {
                "client_id": uuid4(),
                "expected_revision": 0,
                "selection_checked": True,
                "packed": True,
            }
            | changes
        )
    )


def dispatch(**changes):
    return shipments.Dispatch(
        **(
            {
                "client_id": uuid4(),
                "expected_revision": 1,
                "handed_to_carrier": True,
                "carrier": "Synthetic carrier",
                "tracking_reference": "SYNTHETIC-TRACKING",
            }
            | changes
        )
    )


def act(funded, command, **changes):
    ctx, order, *_ = funded
    with ctx[0].begin() as db:
        return shipments.advance(
            db, db.get(User, ctx[1]), UUID(order["id"]), command, **changes
        )


pytestmark = pytest.mark.integration


def test_unpaid_order_never_creates_fulfilment(scenario):
    ctx, order = scenario
    with ctx[0].begin() as db:
        row = db.get(orders.CheckoutOrder, UUID(order["id"]))
        assert shipments.ensure(db, row) is None
        assert orders.read(db, ctx[2], row.id)["fulfilment_tracking"] is None
        with pytest.raises(HTTPException):
            shipments.advance(db, db.get(User, ctx[1]), row.id, packing())


def test_payment_freezes_exact_items_and_original_shorter_promise(funded):
    ctx, order, aid, obs, item_id = funded
    with ctx[0].begin() as db:
        row = db.get(OrderFulfilment, UUID(order["id"]))
        assert row.action_due_at == obs.funded_at + timedelta(days=2)
        assert row.action_due_at <= obs.funded_at + timedelta(days=7)
        item = db.get(LedgerItem, item_id)
        link = db.get(FulfilmentItem, (row.order_id, item_id))
        assert link.quantity == item.quantity
        assert (
            shipments.ensure(db, db.get(orders.CheckoutOrder, row.order_id)).order_id
            == row.order_id
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(FulfilmentEvent)
                .where(FulfilmentEvent.order_id == row.order_id)
            )
            == 1
        )
        tracked = orders.read(db, ctx[2], row.order_id)["fulfilment_tracking"]
        assert not tracked["handover_verified"] and not tracked["release_clock_started"]
        assert (
            tracked["merchant_actions_available"]
            and tracked["collection_deadline"] is None
        )


def test_later_settings_do_not_reprice_or_extend_original_promise(funded):
    from api.modules.commerce.fulfilment_schemas import Update

    ctx, order, *_ = funded
    with ctx[0].begin() as db:
        merchant = db.get(User, ctx[1])
        current = fulfilment.read_merchant(db, merchant)
        config = current["terms"]
        config["pickup"]["ready_within_days"] = 7
        fulfilment.update(
            db, merchant, Update(expected_revision=current["revision"], **config)
        )
        row = db.get(OrderFulfilment, UUID(order["id"]))
        assert row.action_due_at == row.paid_at + timedelta(days=2)


def test_pickup_packing_does_not_notify_or_start_collection_or_release_clock(funded):
    result = act(funded, packing())
    assert result["state"] == "packed" and result["revision"] == 1
    assert not result["pickup_ready_notified"] and result["collection_deadline"] is None
    assert not result["handover_verified"] and not result["release_clock_started"]
    assert result["timeline"][-1]["source"] == "merchant_reported"
    with pytest.raises(HTTPException):
        act(funded, dispatch())


def test_replayed_pack_is_once_and_changed_payload_is_rejected(funded):
    command = packing()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: act(funded, command), range(2)))
    assert all(r["state"] == "packed" for r in results)
    assert results[0]["timeline"] == results[1]["timeline"]
    with pytest.raises(HTTPException):
        act(funded, command.model_copy(update={"expected_revision": 1}))


def test_concurrent_distinct_pack_commands_do_not_duplicate_a_stage(funded):
    def attempt(_):
        try:
            return act(funded, packing())["state"]
        except HTTPException:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["packed", "stale"]


def test_other_buyer_cannot_operate_the_store(funded):
    ctx, order, *_ = funded
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            shipments.advance(db, db.get(User, ctx[2]), UUID(order["id"]), packing())
    with pytest.raises(HTTPException):
        with ctx[0].begin() as db:
            shipments.advance(db, db.get(User, ctx[1]), uuid4(), packing())


def test_original_deadline_is_enforced_without_silent_extension(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        due = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    with pytest.raises(HTTPException):
        act(funded, packing(), now=due)
    with ctx[0]() as db:
        tracked = shipments.view(
            db, db.get(orders.CheckoutOrder, UUID(order["id"])), now=due
        )
        assert tracked["deadline_missed"] and tracked["buyer_decision_required"]
        assert tracked["action_due_at"] == due
        assert tracked["state"] == "preparing" and not tracked["release_clock_started"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("selection_checked", False),
        ("packed", False),
        ("packed", 1),
        ("expected_revision", True),
    ],
)
def test_explicit_packing_checks_are_strict(field, value):
    with pytest.raises(ValidationError):
        packing(**{field: value})


def test_preparation_cannot_be_backdated_before_payment(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        paid_at = db.get(OrderFulfilment, UUID(order["id"])).paid_at
    with pytest.raises(HTTPException):
        act(funded, packing(), now=paid_at - timedelta(seconds=1))


def test_open_payment_recovery_blocks_new_activity(funded):
    ctx, order, aid, obs, item_id = funded
    observe(
        ctx,
        obs.model_copy(
            update={"event_id": str(uuid4()), "charge_id": "extra-" + str(uuid4())}
        ),
    )
    with pytest.raises(HTTPException):
        act(funded, packing())
    with ctx[0]() as db:
        tracked = orders.read(db, ctx[2], UUID(order["id"]))["fulfilment_tracking"]
        assert tracked["payment_blocked"] and not tracked["handover_verified"]


@pytest.mark.parametrize(
    "change",
    [
        {"action_due_at": utcnow() + timedelta(days=30)},
        {"paid_at": utcnow()},
        {"state": "dispatched", "revision": 1},
    ],
)
def test_database_guards_scope_deadline_and_invalid_transition(funded, change):
    ctx, order, *_ = funded
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            db.execute(
                update(OrderFulfilment)
                .where(OrderFulfilment.order_id == UUID(order["id"]))
                .values(**change)
            )


def test_fulfilment_failure_rolls_back_payment_stock_and_ledger(scenario, monkeypatch):
    ctx, order = scenario
    aid = begin(ctx, order)
    original = shipments.ensure

    def fail(db, order, *, now=None):
        original(db, order, now=now)
        raise RuntimeError("Synthetic post-fulfilment failure")

    monkeypatch.setattr(shipments, "ensure", fail)
    with pytest.raises(RuntimeError):
        observe(ctx, evidence(ctx, aid))
    with ctx[0]() as db:
        assert db.get(PaymentAttempt, aid).state == "created"
        assert db.get(CatalogVariant, body(ctx).variant_id).on_hand_base == 10
        assert not db.get(OrderFulfilment, UUID(order["id"]))
        assert not db.scalar(
            select(PaymentReceipt.id).where(PaymentReceipt.attempt_id == aid)
        )
        assert not db.scalar(
            select(LedgerItem.id).where(LedgerItem.order_id == UUID(order["id"]))
        )


def test_delivery_dispatch_is_seller_reported_and_does_not_verify_receipt(request):
    from verification.test_fulfilment import command
    from api.modules.commerce.fulfilment_schemas import Update, Address

    ctx, saved, _ = request.getfixturevalue("prepared")
    with ctx[0].begin() as db:
        fulfilment.update(
            db,
            db.get(User, ctx[1]),
            Update(
                expected_revision=1,
                delivery={
                    "enabled": True,
                    "coverage": "states",
                    "states": ["Lagos"],
                    "fee_minor": 0,
                    "dispatch_within_days": 1,
                    "estimated_min_days": 1,
                    "estimated_max_days": 2,
                },
            ),
        )
        cart = service.view(db, ctx[2])
        review = checkout.prepare(
            db,
            ctx[2],
            command(
                ctx,
                cart,
                method="delivery",
                revision=2,
                address=Address(
                    recipient="Synthetic Buyer",
                    phone="+2348000000000",
                    line="10 Synthetic Market Road",
                    city="Lagos",
                    state="Lagos",
                ),
            ),
        )
        order = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    aid = begin(ctx, order)
    observe(ctx, evidence(ctx, aid, funded_at=utcnow()), now=utcnow())
    scope = (ctx, order)
    with pytest.raises(HTTPException):
        act(scope, dispatch(expected_revision=0))
    act(scope, packing())
    result = act(scope, dispatch())
    assert result["state"] == "dispatched" and not result["handover_verified"]
    assert not result["release_clock_started"] and result["collection_deadline"] is None
    assert result["timeline"][-1]["tracking_reference"] == "SYNTHETIC-TRACKING"
    assert result["timeline"][-1]["source"] == "merchant_reported"
    with ctx[0]() as db:
        row = db.get(OrderFulfilment, UUID(order["id"]))
        assert row.action_due_at == row.paid_at + timedelta(days=1)
        future = shipments.view(
            db,
            db.get(orders.CheckoutOrder, row.order_id),
            now=row.action_due_at + timedelta(days=20),
        )
        assert not future["release_clock_started"] and not future["handover_verified"]


def test_public_merchant_boundary_requires_cookie_csrf_and_owns_records(funded):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.modules.commerce.shipment_http import router
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity import sessions
    from api.v1.database import db as database
    from api.v1.utils.config import settings

    ctx, order, *_ = funded
    app = FastAPI()
    app.add_middleware(BrowserBoundary)
    app.include_router(auth_router)
    app.include_router(router)

    def session():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    with ctx[0].begin() as db:
        seller = sessions.create(db, db.get(User, ctx[1]), settings)
        buyer = sessions.create(db, db.get(User, ctx[2]), settings)
    base = "/api/v1/commerce/fulfilments/merchant"
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get(base).status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], seller.access)
        listing = client.get(base, params={"q": order["reference"]})
        assert (
            listing.status_code == 200
            and "no-store" in listing.headers["cache-control"]
        )
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["reference"] == order["reference"]
        assert client.get(base, params={"q": "%_"}).json()["total"] == 0
        assert client.get(base, params={"page": 0}).status_code == 422
        target = base + "/" + order["id"]
        value = packing().model_dump(mode="json")
        assert client.post(target + "/pack", json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        assert (
            client.post(
                target + "/pack",
                json=value | {"store_id": str(ctx[3])},
                headers=headers,
            ).status_code
            == 422
        )
        result = client.post(target + "/pack", json=value, headers=headers)
        assert (
            result.status_code == 200 and "no-store" in result.headers["cache-control"]
        )
        assert result.json()["tracking"]["state"] == "packed"
        assert not result.json()["tracking"]["release_clock_started"]
        assert (
            client.post(target + "/pack", json=value, headers=headers).status_code
            == 200
        )
        assert (
            client.post(
                base + "/" + str(uuid4()) + "/pack", json=value, headers=headers
            ).status_code
            == 404
        )
        client.cookies.clear()
        client.cookies.set(sessions.cookie_names(settings)["access"], buyer.access)
        assert client.get(target).status_code in {403, 404}


def test_merchant_detail_exposes_only_owned_operational_facts(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        value = shipments.merchant_read(db, db.get(User, ctx[1]), UUID(order["id"]))
        assert value["tracking"]["actions"] == ["pack"]
        assert value["funds_released"] is False
        assert (
            value["items"][0]["product_name"]
            == order["snapshot"]["items"][0]["product_name"]
        )
        assert all(
            k not in value
            for k in ["buyer_id", "payment_reference", "provider_fees", "bank_account"]
        )


def test_another_merchant_cannot_list_read_or_advance_this_store_order(funded):
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import RoleType
    from sqlalchemy import delete

    ctx, order, *_ = funded
    other = uuid4()
    try:
        with ctx[0].begin() as db:
            db.get(User, ctx[2]).role = RoleType.MERCHANT
            db.add(
                Store(
                    id=other,
                    owner_id=ctx[2],
                    store_name="Synthetic other fulfilment store",
                    location="Synthetic",
                    address="Synthetic",
                )
            )
        with ctx[0]() as db:
            assert shipments.merchant_listing(db, db.get(User, ctx[2]))["total"] == 0
        with pytest.raises(HTTPException):
            with ctx[0]() as db:
                shipments.merchant_read(db, db.get(User, ctx[2]), UUID(order["id"]))
        with pytest.raises(HTTPException):
            with ctx[0].begin() as db:
                shipments.advance(
                    db, db.get(User, ctx[2]), UUID(order["id"]), packing()
                )
    finally:
        with ctx[0].begin() as db:
            db.execute(delete(Store).where(Store.id == other))
            db.get(User, ctx[2]).role = RoleType.BUYER
