"""Selective per-item checkout within a store and subset shipping packing tests."""

# ruff: noqa: F401, F811
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import checkout, fulfilment, orders, schemas, service
from api.modules.commerce.models import Cart, CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.shipping import packing
from api.modules.shipping import schemas as shipping_schemas
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_catalog import seeded
from verification.test_fulfilment import pickup
from verification.test_marketplace_cart import (
    body,
    buyer_cart,
    catalog,
    chat,
    identity,
    work,
)


def _sample_address():
    return shipping_schemas.CheckoutAddress(
        recipient="Selective Buyer",
        phone="08030000001",
        line="15 Awolowo Way, Ikeja",
        city="Ikeja",
        state="Lagos",
        country="NG",
    )


def test_checkout_rates_schema_item_keys_optional_and_non_empty():
    store_id = uuid4()
    omitted = shipping_schemas.CheckoutRates(
        client_id=uuid4(),
        store_id=store_id,
        address=_sample_address(),
    )
    assert omitted.item_keys is None

    selected_keys = [uuid4(), uuid4()]
    with_keys = shipping_schemas.CheckoutRates(
        client_id=uuid4(),
        store_id=store_id,
        address=_sample_address(),
        item_keys=selected_keys,
    )
    assert with_keys.item_keys == selected_keys

    with pytest.raises(ValidationError):
        shipping_schemas.CheckoutRates(
            client_id=uuid4(),
            store_id=store_id,
            address=_sample_address(),
            item_keys=[],
        )


def test_validate_selection_rejects_unknown_or_wrong_store_key_with_422():
    store_a = uuid4()
    store_b = uuid4()
    item_a = uuid4()
    item_b = uuid4()
    cart = SimpleNamespace(
        revision=3,
        items=[
            {"key": str(item_a), "store_id": str(store_a)},
            {"key": str(item_b), "store_id": str(store_b)},
        ],
    )
    # Unknown key
    req_unknown = schemas.PrepareCheckout(
        client_id=uuid4(),
        store_id=store_a,
        expected_revision=3,
        expected_totals={item_a: 10000, uuid4(): 5000},
    )
    with pytest.raises(HTTPException) as exc_unknown:
        checkout.validate_selection(MagicMock(), uuid4(), req_unknown, cart, utcnow())
    assert exc_unknown.value.status_code == 422

    # Key belonging to another store
    req_wrong_store = schemas.PrepareCheckout(
        client_id=uuid4(),
        store_id=store_a,
        expected_revision=3,
        expected_totals={item_b: 10000},
    )
    with pytest.raises(HTTPException) as exc_wrong:
        checkout.validate_selection(
            MagicMock(), uuid4(), req_wrong_store, cart, utcnow()
        )
    assert exc_wrong.value.status_code == 422


def test_packing_plan_rejects_unknown_or_wrong_store_item_keys_with_422():
    store_a = uuid4()
    store_b = uuid4()
    item_a = uuid4()
    item_b = uuid4()
    selection = SimpleNamespace(
        revision=1,
        items=[
            {"key": str(item_a), "store_id": str(store_a)},
            {"key": str(item_b), "store_id": str(store_b)},
        ],
    )
    origin = _sample_address().model_dump(mode="json")
    cfg = {
        "revision": 1,
        "origin": origin,
        "profiles": [],
        "assignments": [],
        "default_profile_ids": [],
    }
    with patch("api.modules.shipping.packing.read", return_value=cfg):
        with pytest.raises(HTTPException) as exc_unknown:
            packing.plan(
                MagicMock(),
                uuid4(),
                store_a,
                selection=selection,
                item_keys=[uuid4()],
            )
        assert exc_unknown.value.status_code == 422

        with pytest.raises(HTTPException) as exc_wrong:
            packing.plan(
                MagicMock(),
                uuid4(),
                store_a,
                selection=selection,
                item_keys=[item_b],
            )
        assert exc_wrong.value.status_code == 422


def _add_three_items(ctx):
    """Add 3 distinct catalog products from Store A into buyer's cart."""
    p2, v2, u2 = seeded((ctx[0], ctx[1], ctx[3]))
    p3, v3, u3 = seeded((ctx[0], ctx[1], ctx[3]))
    with ctx[0].begin() as db:
        fulfilment.update(db, db.get(User, ctx[1]), pickup())
        c1 = service.put_item(db, ctx[2], body(ctx))
        c2 = service.put_item(
            db,
            ctx[2],
            schemas.PutItem(
                expected_revision=c1["revision"],
                product_id=p2,
                variant_id=v2,
                unit_id=u2,
                quantity="1",
            ),
        )
        c3 = service.put_item(
            db,
            ctx[2],
            schemas.PutItem(
                expected_revision=c2["revision"],
                product_id=p3,
                variant_id=v3,
                unit_id=u3,
                quantity="1",
            ),
        )
    return c3


def _pickup_choice(settings_revision=1):
    return {
        "method": "pickup",
        "expected_settings_revision": settings_revision,
        "expected_fee_minor": 0,
    }


@pytest.mark.integration
def test_partial_store_checkout_submits_subset_and_leaves_unchecked_item(buyer_cart):
    ctx, _ = buyer_cart
    assert ctx[1] != ctx[2]  # Distinct merchant vs buyer (self-purchase guard)
    try:
        saved = _add_three_items(ctx)
        store_group = next(
            g for g in saved["stores"] if g["store_id"] == str(ctx[3])
        )
        assert len(store_group["items"]) == 3
        chosen = store_group["items"][:2]
        unchecked = store_group["items"][2]

        prepare_req = schemas.PrepareCheckout.model_validate(
            {
                "client_id": str(uuid4()),
                "store_id": str(ctx[3]),
                "expected_revision": saved["revision"],
                "expected_totals": {
                    item["key"]: item["total_minor"] for item in chosen
                },
                "fulfilment": _pickup_choice(),
            }
        )
        with ctx[0].begin() as db:
            review = checkout.prepare(db, ctx[2], prepare_req)
        assert {i["key"] for i in review["snapshot"]["items"]} == {
            i["key"] for i in chosen
        }
        assert review["snapshot"]["merchandise_subtotal_minor"] == sum(
            i["total_minor"] for i in chosen
        )

        with ctx[0].begin() as db:
            order = orders.submit(
                db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
            )
        assert order["status"] == "unpaid"
        assert {i["key"] for i in order["snapshot"]["items"]} == {
            i["key"] for i in chosen
        }

        with ctx[0]() as db:
            cart = db.get(Cart, ctx[2])
            assert cart.revision == saved["revision"] + 1
            remaining_keys = [i["key"] for i in cart.items]
            assert remaining_keys == [unchecked["key"]]
    finally:
        with ctx[0].begin() as db:
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [ctx[2]])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == ctx[2]))
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == ctx[2]))


@pytest.mark.integration
def test_unknown_and_wrong_store_keys_rejected_422_in_db(buyer_cart):
    ctx, _ = buyer_cart
    second_merchant = uuid4()
    second_store = uuid4()
    p_other, v_other, u_other = seeded((ctx[0], ctx[1], ctx[3]))
    try:
        saved = _add_three_items(ctx)
        store_group = next(
            g for g in saved["stores"] if g["store_id"] == str(ctx[3])
        )
        valid_item = store_group["items"][0]

        # Create a second store with its own item in the same buyer's cart
        with ctx[0].begin() as db:
            from api.modules.catalog.models import CatalogProduct

            db.add(
                User(
                    id=second_merchant,
                    email=f"selective-merchant-{second_merchant.hex[:10]}@example.com",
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
                    id=second_store,
                    owner_id=second_merchant,
                    store_name="Second Selective Store",
                    location="Synthetic Lagos",
                    address="12 Test Way",
                    store_status=StoreStatus.ACTIVE,
                )
            )
            db.flush()
            db.get(CatalogProduct, p_other).store_id = second_store
        with ctx[0].begin() as db:
            updated = service.put_item(
                db,
                ctx[2],
                schemas.PutItem(
                    expected_revision=saved["revision"],
                    product_id=p_other,
                    variant_id=v_other,
                    unit_id=u_other,
                    quantity="1",
                ),
            )
        other_group = next(
            g for g in updated["stores"] if g["store_id"] == str(second_store)
        )
        other_item = other_group["items"][0]

        # Unknown item key -> 422
        with pytest.raises(HTTPException) as exc_unknown:
            with ctx[0].begin() as db:
                checkout.prepare(
                    db,
                    ctx[2],
                    schemas.PrepareCheckout.model_validate(
                        {
                            "client_id": str(uuid4()),
                            "store_id": str(ctx[3]),
                            "expected_revision": updated["revision"],
                            "expected_totals": {
                                valid_item["key"]: valid_item["total_minor"],
                                str(uuid4()): 10000,
                            },
                            "fulfilment": _pickup_choice(),
                        }
                    ),
                )
        assert exc_unknown.value.status_code == 422

        # Wrong-store item key -> 422
        with pytest.raises(HTTPException) as exc_wrong_store:
            with ctx[0].begin() as db:
                checkout.prepare(
                    db,
                    ctx[2],
                    schemas.PrepareCheckout.model_validate(
                        {
                            "client_id": str(uuid4()),
                            "store_id": str(ctx[3]),
                            "expected_revision": updated["revision"],
                            "expected_totals": {
                                other_item["key"]: other_item["total_minor"],
                            },
                            "fulfilment": _pickup_choice(),
                        }
                    ),
                )
        assert exc_wrong_store.value.status_code == 422
    finally:
        with ctx[0].begin() as db:
            from sqlalchemy import select
            from api.infrastructure.jobs.models import (
                InboxReceipt,
                OutboxEvent,
                WorkReplayAudit,
            )
            from api.modules.catalog.models import CatalogProduct
            from api.modules.search.models import SearchState
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [ctx[2]])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == ctx[2]))
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == ctx[2]))
            db.execute(delete(CatalogProduct).where(CatalogProduct.id == p_other))
            events = select(OutboxEvent.id).where(
                OutboxEvent.refs["product_id"].astext == str(p_other)
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(SearchState).where(SearchState.product_id == p_other))
            db.execute(delete(Store).where(Store.id == second_store))
            db.execute(delete(User).where(User.id == second_merchant))


@pytest.mark.integration
def test_packing_plan_quotes_only_checked_subset_and_full_store_fallback(buyer_cart):
    ctx, _ = buyer_cart
    saved = _add_three_items(ctx)
    store_group = next(g for g in saved["stores"] if g["store_id"] == str(ctx[3]))
    items = store_group["items"]
    assert len(items) == 3

    profile_id = uuid4()
    with ctx[0].begin() as db:
        merchant = db.get(User, ctx[1])
        shipping_cfg = packing.read(db, ctx[3])
        packing.update(
            db,
            merchant,
            packing.Update.model_validate(
                {
                    "expected_revision": shipping_cfg["revision"],
                    "origin": _sample_address().model_dump(mode="json"),
                    "profiles": [
                        {
                            "id": str(profile_id),
                            "name": "Standard parcel",
                            "category_id": 1,
                            "quantity_kind": "measure",
                            "base_unit": "kg",
                            "content_weight_kg_per_base": "1",
                            "packs": [
                                {
                                    "capacity": "10",
                                    "tare_weight_kg": "0.100",
                                    "dimensions_cm": {
                                        "length": "30",
                                        "width": "20",
                                        "height": "10",
                                    },
                                }
                            ],
                        }
                    ],
                    "assignments": [],
                    "default_profile_ids": [str(profile_id)],
                }
            ),
        )

    subset_keys = [UUID(items[0]["key"]), UUID(items[1]["key"])]
    with ctx[0].begin() as db:
        subset_plan = packing.plan(db, ctx[2], ctx[3], item_keys=subset_keys)
        full_plan = packing.plan(db, ctx[2], ctx[3])

    assert {line["key"] for line in subset_plan["lines"]} == {
        str(k) for k in subset_keys
    }
    assert {p["line_key"] for p in subset_plan["parcels"]} == {
        str(k) for k in subset_keys
    }
    assert len(full_plan["lines"]) == 3
    assert {line["key"] for line in full_plan["lines"]} == {i["key"] for i in items}


@pytest.mark.integration
def test_full_store_checkout_remains_backwards_compatible(buyer_cart):
    ctx, _ = buyer_cart
    try:
        saved = _add_three_items(ctx)
        store_group = next(
            g for g in saved["stores"] if g["store_id"] == str(ctx[3])
        )
        all_items = store_group["items"]
        assert len(all_items) == 3

        prepare_req = schemas.PrepareCheckout.model_validate(
            {
                "client_id": str(uuid4()),
                "store_id": str(ctx[3]),
                "expected_revision": saved["revision"],
                "expected_totals": {
                    item["key"]: item["total_minor"] for item in all_items
                },
                "fulfilment": _pickup_choice(),
            }
        )
        with ctx[0].begin() as db:
            review = checkout.prepare(db, ctx[2], prepare_req)
            order = orders.submit(
                db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
            )
        assert {i["key"] for i in order["snapshot"]["items"]} == {
            i["key"] for i in all_items
        }
        with ctx[0]() as db:
            cart = db.get(Cart, ctx[2])
            assert cart.items == []
            assert cart.revision == saved["revision"] + 1
    finally:
        with ctx[0].begin() as db:
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [ctx[2]])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == ctx[2]))
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id == ctx[2]))
