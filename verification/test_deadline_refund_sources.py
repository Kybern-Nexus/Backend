"""Existing and new authenticated deadline intents enter exact refund coordination."""

# ruff: noqa: F401
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from api.modules.commerce import (
    cancellations,
    deadline_refunds,
    refund_plans,
    shipment_lifecycle,
    shipments,
)
from api.modules.commerce.cancellation_models import (
    CancellationItem,
    RequestCancellation,
)
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import LifecycleEvent
from api.v1.app.user.models.user_model import User
from verification.test_refund_contracts import (
    balances,
    buyer_cart,
    catalog,
    chat,
    core,
    fact,
    funded_fixture,
    identity,
    paid_dispute_scope,
    prepare,
    prepared,
    scenario,
    utcnow,
    work,
)
from verification.test_refund_contracts import (
    refund_scope as refund_scope,
)

pytestmark = pytest.mark.integration


def test_legacy_verified_cancellation_refund_restores_stock_once(request, monkeypatch):
    # Construct a historical purchase without the new disclosed fee policy;
    # do not rewrite immutable paid snapshots to bypass today's consent gate.
    from api.modules.commerce import return_policy

    original = return_policy.snapshot

    def legacy_snapshot(*args, **kwargs):
        value = original(*args, **kwargs)
        value.pop("refund_fees", None)
        return value

    with monkeypatch.context() as patch:
        patch.setattr(return_policy, "snapshot", legacy_snapshot)
        funded = request.getfixturevalue("funded")
    import asyncio
    from types import SimpleNamespace

    from api.modules.catalog.models import CatalogVariant
    from api.modules.commerce import refund_bank as bank
    from api.modules.commerce.after_sales_models import (
        AfterSaleSettlement,
        RefundStockOutcome,
    )
    from api.modules.commerce.after_sales_settlement import auto_stock
    from verification.test_refund_contracts import Banks

    with funded[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        item = db.get(LedgerItem, funded[4])
        profile = bank.provider(db, order)
        variant_id = UUID(item.terms["selection"]["variant_id"])
        before = db.get(CatalogVariant, variant_id).on_hand_base
        cancelled = cancellations.request(
            db,
            funded[0][2],
            order.id,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Synthetic cancellation refund",
                items=[{"item_id": item.id, "quantity": "0.25"}],
            ),
        )
    monkeypatch.setitem(bank.ADAPTERS, profile, Banks(profile))
    account = asyncio.run(
        bank.resolve(
            funded[0][0],
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Resolve(
                client_id=uuid4(), bank_code="001", account_number="0123456789"
            ),
        )
    )
    with funded[0][0].begin() as db:
        bank.confirm(
            db,
            funded[0][2],
            UUID(funded[1]["id"]),
            bank.Confirm(resolution_id=UUID(account["id"]), acknowledged=True),
        )
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        plan = refund_plans.scope(db, order, "cancellation", UUID(cancelled["id"]))
        parts = []
        for line in plan["items"]:
            need = line["amount_minor"]
            for acc, amount in [
                ("commission_pending", line["commission_reversal_minor"]),
                ("fulfilment_pending", line["delivery_minor"]),
                ("taxes_payable", line["buyer_tax_minor"]),
            ]:
                if amount:
                    parts.append(
                        core.Funding(
                            item_id=UUID(line["item_id"]),
                            account=acc,
                            amount_minor=amount,
                        )
                    )
                    need -= amount
            if need:
                parts.append(
                    core.Funding(
                        item_id=UUID(line["item_id"]),
                        account="seller_held",
                        amount_minor=need,
                    )
                )
        quote = core.Quote(
            provider=profile,
            currency="NGN",
            source_version=UUID(plan["version"]),
            amount_minor=plan["amount_minor"],
            fee_minor=0,
            funding=parts,
            provider_fees_refundable=False,
            expires_at=utcnow() + timedelta(minutes=5),
            evidence_reference=str(uuid4()),
        )
        result = core.prepare(
            db,
            order.id,
            UUID(account["id"]),
            "cancellation",
            UUID(cancelled["id"]),
            quote,
            uuid4(),
        )
        operation = db.scalar(
            select(core.RefundOperation).where(
                core.RefundOperation.reference == result["reference"]
            )
        )
        ident = operation.id
        assert db.get(CatalogVariant, variant_id).on_hand_base == before
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact((funded, None, account, profile), ident))
    with funded[0][0].begin() as db:
        settlement = db.scalar(
            select(AfterSaleSettlement).where(AfterSaleSettlement.operation_id == ident)
        )
        event = SimpleNamespace(
            refs={
                "order_id": str(settlement.order_id),
                "settlement_id": str(settlement.id),
            }
        )
        auto_stock(db, event)
        outcome = db.scalar(
            select(RefundStockOutcome).where(
                RefundStockOutcome.settlement_id == settlement.id
            )
        )
        after = db.get(CatalogVariant, variant_id).on_hand_base
        assert outcome.quantity_base > 0 and after == before + outcome.quantity_base
        auto_stock(db, event)
        assert db.get(CatalogVariant, variant_id).on_hand_base == after


@pytest.mark.parametrize("legacy", [False, True])
def test_deadline_cancellation_creates_one_exact_idempotent_refund_source(
    funded, monkeypatch, legacy
):
    before = balances(funded)
    with funded[0][0].begin() as db:
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        tracked = shipments.view(db, order)
        at = tracked["effective_due_at"] + timedelta(seconds=1)
        command = shipment_lifecycle.Command(
            client_id=uuid4(), expected_revision=tracked["lifecycle_revision"]
        )
        with monkeypatch.context() as patch:
            if legacy:
                patch.setattr(deadline_refunds, "ensure", lambda *args, **kwargs: None)
            shipment_lifecycle.perform(
                db,
                db.get(User, funded[0][2]),
                order.id,
                "cancel_requested",
                command,
                now=at,
            )
        if legacy:
            assert (
                db.scalar(
                    select(func.count(RequestCancellation.id)).where(
                        RequestCancellation.order_id == order.id
                    )
                )
                == 0
            )
        deadline_refunds.ensure(db, order, now=at + timedelta(seconds=1))
        deadline_refunds.ensure(db, order, now=at + timedelta(seconds=2))
        sources = refund_plans.all_sources(db, order, now=at + timedelta(seconds=3))
        assert len(sources) == 1 and sources[0]["eligible"]
        row = db.scalar(
            select(RequestCancellation).where(RequestCancellation.order_id == order.id)
        )
        event = db.get(LifecycleEvent, row.deadline_event_id)
        assert event.kind == "cancel_requested" and event.order_id == order.id
        item = db.get(LedgerItem, funded[4])
        selected = db.get(CancellationItem, (row.id, item.id))
        assert selected.quantity == item.quantity
        assert sources[0][
            "amount_minor"
        ] == item.paid_merchandise_minor + item.buyer_tax_minor + (
            item.fulfilment_minor
            if item.terms.get("fulfilment_method") == "delivery"
            else 0
        )
    assert balances(funded) == before


def test_already_refunded_case_quantity_cannot_be_cancelled_again(refund_scope):
    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
        order = db.get(CheckoutOrder, UUID(funded[1]["id"]))
        item = db.get(LedgerItem, funded[4])
        summary = cancellations.summary(db, order)
        assert refund_plans.decimal_quantity(
            summary["available_items"][0]["remaining_quantity"]
        ) == item.quantity - refund_plans.decimal_quantity("0.25")
        with pytest.raises(HTTPException):
            cancellations.request(
                db,
                funded[0][2],
                order.id,
                cancellations.Request(
                    client_id=uuid4(),
                    mode="cancel_now",
                    reason="Synthetic cancellation",
                    items=[{"item_id": item.id, "quantity": str(item.quantity)}],
                ),
            )
        with pytest.raises(DBAPIError), db.begin_nested():
            row = RequestCancellation(
                order_id=order.id,
                buyer_id=order.buyer_id,
                client_id=uuid4(),
                fingerprint="a" * 64,
                mode="cancel_now",
                reason="Synthetic forged quantity",
                requested_at=utcnow(),
            )
            db.add(row)
            db.flush()
            db.add(
                CancellationItem(
                    request_id=row.id, item_id=item.id, quantity=item.quantity
                )
            )
            db.flush()
