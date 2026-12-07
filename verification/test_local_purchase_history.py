"""Real funded/received/disputed facts, never chat assertions or payment counters."""

# ruff: noqa: F401,F811
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.pricepal.ledger_purchases import LedgerPurchaseHistorySource
from api.modules.pricepal.purchases import PurchaseScope
from verification.test_item_disputes import open_dispute, opening
from verification.test_receipt_confirmation import (
    buyer_cart,
    catalog,
    chat,
    confirm,
    funded,
    identity,
    prepared,
    received,
    scenario,
    selection,
    work,
)

pytestmark = pytest.mark.integration


def history(scope, *, source=None, now=None, buyer=None, store=None):
    with scope.ctx[0]() as db:
        return (source or LedgerPurchaseHistorySource()).read(
            db,
            PurchaseScope(store or scope.ctx[3], buyer or scope.ctx[2]),
            as_of=now or utcnow() + timedelta(seconds=5),
        )


def test_verified_handover_and_partial_receipt_do_not_establish_completion(received):
    assert not history(received).complete
    confirm(received, selection(received.item_id, "0.5"))
    assert not history(received).complete
    confirm(received, selection(received.item_id, "0.5"))
    result = history(received)
    assert result.complete and result.completed_count == 1
    assert result.revision.startswith("local-purchases-v2:")
    assert history(received).revision == result.revision


def test_open_dispute_invalidates_completed_history_and_never_reports_zero(received):
    confirm(received, selection(received.item_id, "1"))
    before = history(received)
    assert before.complete and before.completed_count == 1
    open_dispute(
        received.funded,
        opening(received.item_id, "0.5"),
        now=utcnow() + timedelta(seconds=2),
    )
    result = history(received)
    assert not result.complete and result.completed_count is None


def test_other_store_and_unregistered_actor_cannot_import_completed_purchase(received):
    confirm(received, selection(received.item_id, "1"))
    assert not history(received, store=uuid4()).complete
    assert not history(received, buyer=uuid4()).complete


def test_bounded_scan_never_claims_partial_lifetime_completeness(received):
    confirm(received, selection(received.item_id, "1"))
    source = LedgerPurchaseHistorySource()
    source.MAX_ORDERS = 0
    assert not history(received, source=source).complete
    source.MAX_ORDERS = 100
    source.MAX_ITEMS = 0
    assert not history(received, source=source).complete


def test_future_receipt_cannot_activate_current_pricing(received):
    confirm(
        received, selection(received.item_id, "1"), now=utcnow() + timedelta(days=1)
    )
    assert not history(received, now=utcnow()).complete


def test_verified_empty_modern_store_history_is_first_time_not_other_store_history(
    chat,
):
    factory, _, buyer, store, *_ = chat
    with factory() as db:
        result = LedgerPurchaseHistorySource().read(
            db, PurchaseScope(store, buyer), as_of=utcnow()
        )
        assert result.complete and result.completed_count == 0


def test_fresh_database_without_retired_orders_still_has_modern_history(chat):
    from sqlalchemy import inspect, text

    factory, _, buyer, store, *_ = chat
    with factory() as db:
        assert db.get_bind().url.database == "backend_verify"
        # Transactional DDL exercises a genuinely absent table even when another
        # fixture has created the retired schema; rollback restores it afterwards.
        if inspect(db.connection()).has_table("orders"):
            hidden = "verification_hidden_orders_" + uuid4().hex
            db.execute(text('ALTER TABLE orders RENAME TO "' + hidden + '"'))
        try:
            assert not inspect(db.connection()).has_table("orders")
            result = LedgerPurchaseHistorySource().read(
                db, PurchaseScope(store, buyer), as_of=utcnow()
            )
            assert result.complete and result.completed_count == 0
        finally:
            db.rollback()


@pytest.mark.parametrize("unscoped", [False, True])
def test_legacy_order_cannot_manufacture_complete_history(chat, unscoped):
    from api.v1.app.cart.models.order_model import Order
    from api.v1.app.enums.enums import DeliveryStatus, OrderStatus, PaymentStatus

    factory, seller, buyer, store, *_ = chat
    with factory() as db:
        db.add(
            Order(
                user_id=buyer,
                seller_id=None if unscoped else seller,
                total_amount=100,
                payment_details={},
                delivery_address="Synthetic address",
                items={},
                order_status=OrderStatus.delivered,
                delivery_status=DeliveryStatus.delivered,
                payment_status=PaymentStatus.successful,
            )
        )
        db.flush()
        result = LedgerPurchaseHistorySource().read(
            db, PurchaseScope(store, buyer), as_of=utcnow()
        )
        assert not result.complete and result.completed_count is None
        db.rollback()


def test_live_local_source_activates_only_authorized_introductory_reason(chat):
    from api.modules.conversations import schemas, service
    from api.modules.pricepal.service import decide
    from api.v1.app.user.models.user_model import User
    from verification.test_pricepal_service import request

    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        service.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                expected_version=0, rules=schemas.Rules(priorities=["new_customers"])
            ),
        )
        result = decide(db, db.get(User, buyer), nid, request(db, nid))
        assert "introductory_pricing" in result["decision"]["reasons"]
        assert "completed_purchases" not in result["decision"]
        assert "purchase_history" not in result
