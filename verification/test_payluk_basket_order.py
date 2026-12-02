"""Basket planning consumes real immutable reviews/orders without funding them."""

# ruff: noqa: F401, F811
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from api.infrastructure.payluk_basket_plan import build
from api.modules.commerce import checkout, orders, schemas, service
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from verification.test_catalog import seeded
from verification.test_checkout_orders import (
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    work,
)
from verification.test_fulfilment import command

pytestmark = pytest.mark.integration


def test_real_two_line_order_can_be_planned_without_creating_payment_authority(
    prepared,
):
    ctx, saved, _ = prepared
    factory, merchant, buyer, store = ctx[:4]
    product, variant, unit = seeded(
        (factory, merchant, store), name="Second synthetic product"
    )
    with factory.begin() as db:
        cart = service.put_item(
            db,
            buyer,
            schemas.PutItem(
                product_id=product,
                variant_id=variant,
                unit_id=unit,
                quantity="1",
                expected_revision=saved["revision"],
            ),
        )
        review = checkout.prepare(db, buyer, command(ctx, cart))
        order = orders.submit(
            db, buyer, UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    with factory() as db:
        row = db.get(CheckoutOrder, UUID(order["id"]))
        plan = build(row.snapshot)
        assert len(plan.lines) == 2
        assert set(line.line_key for line in plan.lines) == {
            line["key"] for line in row.snapshot["items"]
        }
        assert plan.total_minor == row.snapshot["known_total_minor"]
        assert row.status == "unpaid"
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaymentAttempt)
                .where(PaymentAttempt.order_id == row.id)
            )
            == 0
        )
