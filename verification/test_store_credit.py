"""Actual cash-only funding plus seller debt, retries and refund restoration."""

# ruff: noqa: F401,F811
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import (
    cancellations,
    checkout,
    orders,
    payments,
    refund_plans,
    service,
)
from api.modules.commerce import store_credit as credit
from api.modules.commerce.after_sales_models import AfterSaleSettlement
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.schemas import PrepareCheckout
from api.modules.commerce.store_credit_models import (
    StoreCredit,
    StoreCreditEvent,
    StoreCreditUse,
)
from verification.test_commerce_ledger import begin, evidence, observe, quote
from verification.test_fulfilment import command as pickup_command
from verification.test_marketplace_cart import body, checkout_body
from verification.test_order_fulfilment import (
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def credited(buyer_cart):
    # An immutable restoration grant stands for already verified historical
    # refund settlement; no public writer can seed a customer's credit.
    ctx, _ = buyer_cart
    from api.modules.catalog.models import CatalogProduct
    from api.modules.commerce import fulfilment
    from api.v1.app.user.models.user_model import User
    from verification.test_fulfilment import command as pickup_command
    from verification.test_fulfilment import pickup

    saved = None
    with ctx[0].begin() as db:
        db.get(CatalogProduct, body(ctx).product_id).asking_price_minor = 200000
        fulfilment.update(db, db.get(User, ctx[1]), pickup())
        saved = service.put_item(
            db,
            ctx[2],
            body(ctx, expected_revision=service.view(db, ctx[2])["revision"]),
        )
        reviewed = checkout.prepare(db, ctx[2], pickup_command(ctx, saved))
        historical = orders.submit(
            db, ctx[2], UUID(reviewed["id"]), orders.Submit(client_id=uuid4())
        )
        historical_id = UUID(historical["id"])
        # Use a genuine funded item's settlement as the FK/source; the existing
        # provider-neutral evidence fixture supplies canonical money authority.
    aid = begin(ctx, historical, quote(historical))
    observe(ctx, evidence(ctx, aid), now=utcnow() + timedelta(seconds=2))
    with ctx[0].begin() as db:
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == historical_id))
        canceled = cancellations.request(
            db,
            ctx[2],
            historical_id,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Historical synthetic refund",
                items=[{"item_id": item.id, "quantity": "0.1"}],
            ),
            now=item.created_at + timedelta(seconds=1),
        )
        from api.modules.commerce.after_sales_settlement import record

        settlement = record(
            db,
            db.get(CheckoutOrder, historical_id),
            "cancellation",
            UUID(canceled["id"]),
            {
                "item_id": str(item.id),
                "refund_quantity": "0.1",
                "reason": "undispatched_cancellation",
                "amount_minor": 0,
            },
            now=item.created_at + timedelta(seconds=2),
        )
        grant = StoreCredit(
            id=uuid4(),
            buyer_id=ctx[2],
            seller_id=ctx[1],
            store_id=ctx[3],
            settlement_id=settlement.id,
            amount_minor=20000,
            policy=credit.POLICY,
            created_at=utcnow(),
        )
        db.add(grant)
        db.flush()
        gid = grant.id
    try:
        yield ctx, gid
    finally:
        with ctx[0].begin() as db:
            order_ids = list(
                db.scalars(
                    select(StoreCreditUse.order_id).where(
                        StoreCreditUse.buyer_id == ctx[2]
                    )
                )
            )
            if order_ids:
                db.execute(
                    delete(StoreCreditEvent).where(
                        StoreCreditEvent.order_id.in_(order_ids)
                    )
                )
            db.execute(delete(StoreCreditUse).where(StoreCreditUse.buyer_id == ctx[2]))
            db.execute(delete(StoreCredit).where(StoreCredit.buyer_id == ctx[2]))
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, [ctx[2]])
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id == ctx[2]))


def new_order(credited, *, amount=20000):
    ctx, _ = credited
    with ctx[0].begin() as db:
        saved = service.put_item(
            db,
            ctx[2],
            body(ctx, expected_revision=service.view(db, ctx[2])["revision"]),
        )
        command = pickup_command(ctx, saved).model_copy(
            update={"store_credit_minor": amount}
        )
        review = checkout.prepare(db, ctx[2], command)
        return orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )


def test_credit_has_same_store_and_buyer_boundary(credited):
    ctx, gid = credited
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
        assert credit.balance(db, ctx[1], ctx[3])["available_minor"] == 0
        assert credit.balance(db, ctx[2], uuid4())["available_minor"] == 0


def test_seller_obligation_survives_reservation_and_cancel_until_actual_payment(
    credited,
):
    from api.modules.commerce import ledger, payouts, seller_obligations
    from api.v1.app.user.models.user_model import User

    ctx, _ = credited
    with ctx[0]() as db:
        values = seller_obligations.assess(db, ctx[3], ctx[1])
        assert values["cash_refund_owed_minor"] == "0"
        assert values["store_credit_owed_minor"] == "20000"
        assert values["store_credit_reserved_minor"] == "0"
        assert not values["refund_obligations_block_payout"]
        assert not payouts.unresolved_store(db, ctx[3])
        assert not seller_obligations.blocks_payout(db, uuid4())
        summary = ledger.merchant_summary(db, db.get(User, ctx[1]))
        assert summary["store_credit_owed_minor"] == "20000"
        assert summary["withdrawals_enabled"] is False
    order = new_order(credited)
    with ctx[0].begin() as db:
        values = seller_obligations.assess(db, ctx[3], ctx[1])
        assert values["store_credit_owed_minor"] == "20000"
        assert values["store_credit_reserved_minor"] == "20000"
        orders.cancel(db, ctx[2], UUID(order["id"]))
        values = seller_obligations.assess(db, ctx[3], ctx[1])
        assert values["store_credit_owed_minor"] == "20000"
        assert values["store_credit_reserved_minor"] == "0"
    paid = new_order(credited)
    aid = begin(ctx, paid, quote(paid))
    observe(ctx, evidence(ctx, aid), now=utcnow() + timedelta(seconds=2))
    with ctx[0]() as db:
        values = seller_obligations.assess(db, ctx[3], ctx[1])
        assert values["store_credit_owed_minor"] == "0"
        assert not values["refund_obligations_block_payout"]
        assert not seller_obligations.blocks_payout(db, ctx[3])


def test_original_seller_debt_survives_store_owner_change(credited):
    from api.modules.commerce import seller_obligations
    from api.v1.app.store.models.store_model import Store

    ctx, _ = credited
    with ctx[0]() as db:
        db.get(Store, ctx[3]).owner_id = ctx[2]
        db.flush()
        assert (
            seller_obligations.assess(db, ctx[3], ctx[1])["store_credit_owed_minor"]
            == "20000"
        )
        assert (
            seller_obligations.assess(db, ctx[3], ctx[2])["store_credit_owed_minor"]
            == "0"
        )
        assert not seller_obligations.blocks_payout(db, ctx[3])


def test_outstanding_cash_refund_blocks_internal_payout_before_reservation(shortfall):
    from api.modules.commerce import payouts
    from api.v1.app.user.models.user_model import User

    ctx, _, _, _, _ = shortfall
    now = utcnow()
    quote = payouts.TrustedPayoutQuote(
        store_id=ctx[3],
        provider="payluk",
        beneficiary_token="synthetic-bank-token",
        quote_id="synthetic-quote",
        amount_minor=100000,
        fee_minor=1000,
        bank_net_minor=99000,
        min_amount_minor=1,
        max_amount_minor=1000000,
        issued_at=now,
        expires_at=now + timedelta(minutes=1),
    )
    with ctx[0]() as db:
        with pytest.raises(HTTPException) as refused:
            payouts.request(
                db,
                db.get(User, ctx[1]),
                payouts.Request(client_id=uuid4(), amount_minor=100000),
                quote,
                now=now,
            )
        assert "reconciliation" in refused.value.detail


def test_review_shows_goods_credit_and_cash_without_consuming(credited):
    ctx, gid = credited
    with ctx[0].begin() as db:
        saved = service.put_item(
            db,
            ctx[2],
            body(ctx, expected_revision=service.view(db, ctx[2])["revision"]),
        )
        command = pickup_command(ctx, saved).model_copy(
            update={"store_credit_minor": 20000}
        )
        result = checkout.prepare(db, ctx[2], command)
        snap = result["snapshot"]
        assert (
            snap["goods_subtotal_minor"] - 20000 == snap["merchandise_subtotal_minor"]
        )
        assert (
            snap["items"][0]["goods_total_minor"] - 20000
            == snap["items"][0]["total_minor"]
        )
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
        assert checkout.prepare(db, ctx[2], command) == result


def test_unsupported_remaining_cash_is_rejected(credited):
    ctx, gid = credited
    with ctx[0].begin() as db:
        saved = service.put_item(
            db,
            ctx[2],
            body(ctx, expected_revision=service.view(db, ctx[2])["revision"]),
        )
        command = pickup_command(ctx, saved).model_copy(
            update={"store_credit_minor": 20000}
        )
        # Use the real configured provider floor and authoritative catalog price.
        from api.modules.catalog.models import CatalogProduct

        product = db.get(CatalogProduct, body(ctx).product_id)
        product.asking_price_minor = 100000
        command = command.model_copy(
            update={
                "expected_totals": {UUID(saved["stores"][0]["items"][0]["key"]): 100000}
            }
        )
        with pytest.raises(HTTPException) as denied:
            checkout.prepare(db, ctx[2], command)
        assert "minimum cash payment" in denied.value.detail


def test_submit_reserves_once_cancel_returns_credit(credited):
    ctx, gid = credited
    order = new_order(credited)
    with ctx[0].begin() as db:
        row = db.get(CheckoutOrder, UUID(order["id"]))
        credit.reserve(db, row)
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 0
        orders.cancel(db, ctx[2], row.id)
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000


def test_cash_funding_consumes_credit_once_and_refund_restores(credited):
    ctx, gid = credited
    order = new_order(credited)
    aid = begin(ctx, order, quote(order))
    obs = evidence(ctx, aid)
    assert (
        observe(ctx, obs, now=utcnow() + timedelta(seconds=2))["state"] == "confirmed"
    )
    assert (
        observe(ctx, obs, now=utcnow() + timedelta(seconds=2))["state"] == "confirmed"
    )
    with ctx[0].begin() as db:
        row = db.get(CheckoutOrder, UUID(order["id"]))
        use = db.get(StoreCreditUse, row.id)
        assert use.state == "consumed"
        from api.modules.commerce.shipments import merchant_record

        assert merchant_record(db, row)["store_credit"]["amount_minor"] == 20000
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 0
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == row.id))
        assert (
            item.paid_merchandise_minor == order["snapshot"]["items"][0]["total_minor"]
        )
        assert (
            item.commission_basis_minor
            == order["snapshot"]["items"][0]["agreed_total_minor"]
        )
        cancelled = cancellations.request(
            db,
            ctx[2],
            row.id,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Refund a credit-funded order",
                items=[{"item_id": item.id, "quantity": str(item.quantity)}],
            ),
            now=obs.funded_at + timedelta(seconds=1),
        )
        cancel_id = UUID(cancelled["id"])
    import asyncio

    from api.modules.commerce import refund_bank, refund_execution
    from api.modules.commerce.after_sales_models import RefundOperation
    from verification.test_refund_contracts import Banks
    from verification.test_refund_contracts import fact as bank_fact

    # No provider fee in this synthetic transaction, so no voluntary deduction.
    profile = "synthetic_verified"
    from unittest.mock import patch

    with patch.dict(refund_bank.ADAPTERS, {profile: Banks(profile)}):
        resolved = asyncio.run(
            refund_bank.resolve(
                ctx[0],
                ctx[2],
                UUID(order["id"]),
                refund_bank.Resolve(
                    client_id=uuid4(), bank_code="001", account_number="0123456789"
                ),
            )
        )
        with ctx[0].begin() as db:
            account = refund_bank.confirm(
                db,
                ctx[2],
                UUID(order["id"]),
                refund_bank.Confirm(
                    resolution_id=UUID(resolved["id"]), acknowledged=True
                ),
            )
            row = db.get(CheckoutOrder, UUID(order["id"]))
            plan = refund_plans.scope(
                db,
                row,
                "cancellation",
                cancel_id,
                now=obs.funded_at + timedelta(seconds=2),
            )
            parts = []
            for line in plan["items"]:
                for account_name, value in [
                    ("commission_pending", line["commission_reversal_minor"]),
                    (
                        "seller_held",
                        line["amount_minor"] - line["commission_reversal_minor"],
                    ),
                ]:
                    if value:
                        parts.append(
                            refund_execution.Funding(
                                item_id=UUID(line["item_id"]),
                                account=account_name,
                                amount_minor=value,
                            )
                        )
            q = refund_execution.Quote(
                provider=profile,
                currency="NGN",
                source_version=UUID(plan["version"]),
                amount_minor=plan["amount_minor"],
                fee_minor=0,
                funding=parts,
                provider_fees_refundable=True,
                expires_at=utcnow() + timedelta(minutes=2),
                evidence_reference="synthetic-credit-refund",
            )
            result = refund_execution.prepare(
                db,
                row.id,
                UUID(account["id"]),
                "cancellation",
                cancel_id,
                q,
                uuid4(),
                now=obs.funded_at + timedelta(seconds=2),
            )
            operation = db.scalar(
                select(RefundOperation).where(
                    RefundOperation.reference == result["reference"]
                )
            )
            ident = operation.id
        with ctx[0].begin() as db:
            refund_execution.claim(db, ident, now=obs.funded_at + timedelta(seconds=3))
        funded = (ctx, order, aid, obs, item.id)
        value = bank_fact((funded, None, account, profile), ident).model_copy(
            update={"observed_at": obs.funded_at + timedelta(seconds=4)}
        )
        with ctx[0].begin() as db:
            refund_execution.observe(
                db, ident, value, now=obs.funded_at + timedelta(seconds=5)
            )
            assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
            from api.modules.commerce.after_sales_http import overview
            from api.v1.app.user.models.user_model import User

            assert (
                overview(db, db.get(User, ctx[2]), UUID(order["id"]))[
                    "store_credit_restored_minor"
                ]
                == 20000
            )
            refund_execution.observe(
                db, ident, value, now=obs.funded_at + timedelta(seconds=5)
            )
            assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
            from api.modules.commerce.ledger_models import LedgerJournal

            journals = list(
                db.scalars(
                    select(LedgerJournal).where(
                        LedgerJournal.order_id == UUID(order["id"])
                    )
                )
            )
            for journal in journals:
                assert (
                    sum(
                        db.scalars(
                            select(LedgerEntry.amount_minor).where(
                                LedgerEntry.journal_id == journal.id
                            )
                        )
                    )
                    == 0
                )


# This second fixture exercises the actual grant-producing refund workflow.
from verification.test_payluk_capture_workflow import capture
from verification.test_payluk_order_bindings import case as original_payluk_case


@pytest.fixture(name="case")
def fee_case(request, monkeypatch, chat):
    import verification.test_payluk_order_bindings as bindings
    from api.modules.catalog.models import CatalogProduct

    ctx = chat
    with ctx[0].begin() as db:
        from api.v1.app.store.models.store_model import Store

        db.get(Store, ctx[3]).store_name = "Synthetic Credit Store"
        db.get(CatalogProduct, body(ctx).product_id).asking_price_minor = 1000000
    original = bindings.quote

    def quote_with_fee(order):
        result = original(order)
        return result.model_copy(
            update={"provider_fees": {k: 20000 for k in result.provider_fees}}
        )

    monkeypatch.setattr(bindings, "quote", quote_with_fee)
    source = original_payluk_case.__wrapped__(request.getfixturevalue("scenario"))
    value = next(source)
    value[2].data["fee"] = 200
    try:
        yield value
    finally:
        try:
            next(source)
        except StopIteration:
            pass


@pytest.fixture
def shortfall(capture, monkeypatch):
    from api.infrastructure import payluk_application
    from api.modules.buyer_wallet import accounting, refunds
    from api.modules.buyer_wallet.models import (
        WalletCredit,
        WalletObservation,
        WalletRefund,
    )
    from api.modules.catalog.models import CatalogProduct
    from api.modules.commerce import disputes
    from api.modules.commerce.after_sales_models import NetReleaseBasis
    from api.modules.commerce.payment_models import PaymentAttempt
    from verification.test_buyer_wallet_workflow import RefundAPI, run_refund
    from verification.test_mutual_resolutions import accept, propose
    from verification.test_payluk_application import verified

    scope = capture
    ctx = scope[0]
    cfg, at = verified(scope)
    cfg = cfg.model_copy(update={"PAYLUK_STAGING_BUYER_WALLET_ENABLED": True})
    for module in (refunds, accounting, credit, refund_plans):
        monkeypatch.setattr(module, "utcnow", lambda: at + timedelta(seconds=10))
    with ctx[0].begin() as db:
        payluk_application.apply_capture(db, ctx[2], scope[1], config=cfg, now=at)
        order = db.get(CheckoutOrder, db.get(PaymentAttempt, scope[1]).order_id)
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        oid, iid = order.id, item.id
        opened = disputes.open_case(
            db,
            ctx[2],
            order.id,
            disputes.OpenCase(
                client_id=uuid4(),
                reason="incorrect",
                detail="Synthetic wrong product",
                items=[{"item_id": item.id, "quantity": str(item.quantity)}],
            ),
            now=at + timedelta(seconds=1),
        )
        order_view = orders.output(order, db=db)
    paid = (ctx, order_view, scope[1], SimpleNamespace(funded_at=at), iid)
    proposal = propose(paid, opened, now=at + timedelta(seconds=2))
    accept(paid, opened, proposal, now=at + timedelta(seconds=3))
    with ctx[0].begin() as db:
        assert refunds.prepare(db, db.get(CheckoutOrder, oid), cfg)
        ident = db.scalar(select(WalletRefund.id).where(WalletRefund.order_id == oid))
    refund_scope = (ctx, cfg, ident, scope)

    class API(RefundAPI):
        async def credit_candidates(self, *args):
            result = await super().credit_candidates(*args)
            result["amount"] -= result["fee"]
            return result

    api = API(refund_scope)
    for _ in range(9):
        run_refund(refund_scope, api)
    with ctx[0]() as db:
        row = db.get(WalletRefund, ident)
        assert row.state == "partial", row.reason
        assert row.expected_minor == 1000000 and row.credited_minor == 980000
        reference = row.reference
    try:
        yield ctx, cfg, reference, oid, ident
    finally:
        with ctx[0].begin() as db:
            order_ids = list(
                db.scalars(
                    select(StoreCreditUse.order_id).where(
                        StoreCreditUse.buyer_id == ctx[2]
                    )
                )
            )
            if order_ids:
                db.execute(
                    delete(StoreCreditEvent).where(
                        StoreCreditEvent.order_id.in_(order_ids)
                    )
                )
            db.execute(delete(StoreCreditUse).where(StoreCreditUse.buyer_id == ctx[2]))
            db.execute(delete(StoreCredit).where(StoreCredit.buyer_id == ctx[2]))
            db.execute(
                delete(WalletObservation).where(WalletObservation.refund_id == ident)
            )
            db.execute(delete(WalletCredit).where(WalletCredit.refund_id == ident))
            db.execute(delete(WalletRefund).where(WalletRefund.id == ident))


def test_verified_shortfall_requires_exact_buyer_consent_and_is_not_wallet_cash(
    shortfall,
):
    from api.modules.buyer_wallet import service as wallet
    from api.modules.commerce import seller_obligations

    ctx, cfg, reference, oid, ident = shortfall
    with ctx[0].begin() as db:
        initial = seller_obligations.assess(db, ctx[3], ctx[1])
        assert initial["cash_refund_owed_minor"] == "20000"
        assert initial["store_credit_owed_minor"] == "0"
        with pytest.raises(HTTPException):
            credit.accept_shortfall(
                db, ctx[1], reference, acknowledged=True, expected_minor=20000
            )
        with pytest.raises(HTTPException):
            credit.accept_shortfall(
                db, ctx[2], reference, acknowledged=False, expected_minor=20000
            )
        with pytest.raises(HTTPException):
            credit.accept_shortfall(
                db, ctx[2], reference, acknowledged=True, expected_minor=10000
            )
        grant = credit.accept_shortfall(
            db, ctx[2], reference, acknowledged=True, expected_minor=20000
        )
        assert (
            credit.accept_shortfall(
                db, ctx[2], reference, acknowledged=True, expected_minor=20000
            ).id
            == grant.id
        )
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
        liabilities = seller_obligations.assess(db, ctx[3], ctx[1])
        assert liabilities["cash_refund_owed_minor"] == "0"
        assert liabilities["store_credit_owed_minor"] == "20000"
        assert not liabilities["refund_obligations_block_payout"]
        assert wallet.totals(db, ctx[2], cfg)["available_minor"] == 980000
        assert wallet.totals(db, ctx[2], cfg)["refund_pending_minor"] == 0
        assert wallet.totals(db, ctx[2], cfg)["same_store_credit_issued_minor"] == 20000
        fact = db.scalar(
            select(AfterSaleSettlement).where(AfterSaleSettlement.order_id == oid)
        )
        assert fact.data["store_credit_grant_id"] == str(grant.id)
        assert not fact.data["cash_payment_confirmed"]
        from api.modules.buyer_wallet.models import WalletRefund

        db.get(WalletRefund, ident).state = "review"
        db.flush()
        reviewed = seller_obligations.assess(db, ctx[3], ctx[1])
        assert reviewed["refund_obligations_require_review"]
        assert reviewed["refund_obligations_block_payout"]


def test_failed_payment_frees_credit_but_late_capture_cannot_reuse_it(credited):
    from api.modules.commerce.payment_models import PaymentAttempt

    ctx, _ = credited
    first = new_order(credited)
    aid = begin(ctx, first, quote(first))
    failed = evidence(ctx, aid, outcome="failed", funded_at=None)
    assert observe(ctx, failed)["state"] == "failed"
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
    second = new_order(credited)
    late = evidence(ctx, aid)
    assert (
        observe(ctx, late, now=late.funded_at + timedelta(seconds=1))["state"]
        == "refund_required"
    )
    with ctx[0].begin() as db:
        assert db.get(StoreCreditUse, UUID(first["id"])).state == "released"
        assert db.get(StoreCreditUse, UUID(second["id"])).state == "reserved"
        assert (
            db.scalar(
                select(LedgerItem.id).where(LedgerItem.order_id == UUID(first["id"]))
            )
            is None
        )


def test_parallel_payment_retries_cannot_reserve_same_credit(credited):
    ctx, _ = credited
    first = new_order(credited)
    with ctx[0].begin() as db:
        credit.lock(db, ctx[2])
        credit.release_safe(db, db.get(StoreCreditUse, UUID(first["id"])))
    second = new_order(credited)
    with ctx[0].begin() as db:
        credit.lock(db, ctx[2])
        credit.release_safe(db, db.get(StoreCreditUse, UUID(second["id"])))

    def attempt(ident):
        try:
            with ctx[0].begin() as db:
                order = db.scalar(
                    select(CheckoutOrder)
                    .where(CheckoutOrder.id == UUID(ident))
                    .with_for_update()
                )
                credit.reserve(db, order)
            return True
        except HTTPException:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [first["id"], second["id"]]))
    assert sorted(results) == [False, True]


@pytest.mark.parametrize("pending", [False, True])
def test_expiry_releases_only_orders_without_uncertain_payments(
    credited, monkeypatch, pending
):
    ctx, _ = credited
    order = new_order(credited)
    if pending:
        aid = begin(ctx, order, quote(order))
        with ctx[0].begin() as db:
            payments.dispatch_result(db, aid, uncertain=True)
    monkeypatch.setattr(
        credit, "utcnow", lambda: order["expires_at"] + timedelta(seconds=1)
    )
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == (
            0 if pending else 20000
        )


import os


@pytest.mark.skipif(
    os.getenv("MARTSPLAZA_STORE_CREDIT_BROWSER") != "1",
    reason="Explicit isolated real-browser run; requires frontend production build",
)
def test_real_browser_accepts_credit_and_uses_checkout_without_fake_cash(
    shortfall, monkeypatch
):
    import json
    import socket
    import subprocess
    import threading
    import time
    from pathlib import Path

    import uvicorn
    from fastapi import FastAPI

    import api.v1.utils.config as configuration
    from api.infrastructure.identity import http as auth
    from api.infrastructure.identity import sessions
    from api.infrastructure.identity.limiting import BrowserRateLimit
    from api.v1.app.router.routers import api_router
    from api.v1.app.user.models.user_model import User
    from api.v1.database.db import get_db

    ctx, cfg, reference, oid, _ = shortfall
    cfg = cfg.model_copy(update={"CORS_ORIGINS": ["http://127.0.0.1:3011"]})
    monkeypatch.setattr(auth, "settings", cfg)
    monkeypatch.setattr(configuration, "settings", cfg)
    app = FastAPI()
    app.include_router(api_router)

    def database():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database

    def limits(dependant):
        for d in dependant.dependencies:
            if isinstance(d.call, BrowserRateLimit):
                app.dependency_overrides[d.call] = lambda: None
            limits(d)

    for route in app.routes:
        if hasattr(route, "dependant"):
            limits(route.dependant)
    with ctx[0].begin() as db:
        pair = sessions.create(db, db.get(User, ctx[2]), cfg)
        merchant_pair = sessions.create(db, db.get(User, ctx[1]), cfg)
        order = db.get(CheckoutOrder, oid)
        line = order.snapshot["items"][0]
        data = {
            "cookieName": sessions.cookie_names(cfg)["access"],
            "access": pair.access,
            "merchantAccess": merchant_pair.access,
            "order": str(oid),
            "store": str(order.store_id),
            "storeName": order.snapshot["store_name"],
            "selection": {
                k: line[k] for k in ("product_id", "variant_id", "unit_id", "quantity")
            },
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
    logs = artifacts / "store-credit-browser-server.log"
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
                ["node", "e2e/store-credit-runtime.mjs"],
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


def test_retention_preserves_released_credit_and_debt_audit(credited):
    from api.modules.commerce import retention

    ctx, _ = credited
    order = new_order(credited)
    with ctx[0].begin() as db:
        orders.cancel(db, ctx[2], UUID(order["id"]))
        result = retention.cleanup(
            db, now=order["expires_at"] + timedelta(days=40), dry_run=False
        )
        assert result["unpaid_orders"] == 0
        assert db.get(CheckoutOrder, UUID(order["id"])) is not None
        assert db.get(StoreCreditUse, UUID(order["id"])).state == "released"
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000


def test_cookie_api_enforces_csrf_exact_consent_and_buyer_ownership(shortfall):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity import http as auth
    from api.infrastructure.identity import sessions
    from api.modules.commerce import store_credit_http as http
    from api.v1.app.user.models.user_model import User
    from api.v1.database.db import get_db
    from api.v1.utils.config import settings

    ctx, cfg, reference, _, _ = shortfall
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(http.router)

    def database():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[http.limit] = lambda: None
    with ctx[0].begin() as db:
        buyer = sessions.create(db, db.get(User, ctx[2]), settings)
        seller = sessions.create(db, db.get(User, ctx[1]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        cookie = sessions.cookie_names(settings)["access"]
        client.cookies.set(cookie, buyer.access)
        root = "/api/v1/commerce/store-credit"
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        body = {"expected_minor": 20000, "acknowledged": True, "policy": credit.POLICY}
        url = root + "/refunds/" + reference + "/accept"
        assert client.post(url, json=body).status_code == 403
        headers = {"X-CSRF-Token": token}
        assert (
            client.post(
                url, json={**body, "acknowledged": False}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(
                url, json={**body, "expected_minor": 10000}, headers=headers
            ).status_code
            == 409
        )
        response = client.post(url, json=body, headers=headers)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store, private"
        assert client.post(url, json=body, headers=headers).status_code == 200
        assert (
            client.get(root + "/stores/" + str(ctx[3])).json()["available_minor"]
            == 20000
        )
        client.cookies.clear()
        client.cookies.set(cookie, seller.access)
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert (
            client.post(url, json=body, headers={"X-CSRF-Token": token}).status_code
            == 404
        )
        assert (
            client.get(root + "/stores/" + str(ctx[3])).json()["available_minor"] == 0
        )


def test_database_rejects_rewriting_granted_credit(credited):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    ctx, gid = credited
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(
                    update(StoreCredit)
                    .where(StoreCredit.id == gid)
                    .values(amount_minor=20001)
                )
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000


def test_verified_recovery_refund_releases_credit_without_allocating_goods(credited):
    ctx, _ = credited
    order = new_order(credited)
    aid = begin(ctx, order, quote(order))
    bad = evidence(ctx, aid, funded_at=order["expires_at"] + timedelta(seconds=1))
    assert (
        observe(ctx, bad, now=bad.funded_at + timedelta(seconds=1))["state"]
        == "refund_required"
    )
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 0
        assert db.get(StoreCreditUse, UUID(order["id"])).state == "reserved"
    recovered = evidence(
        ctx, aid, outcome="refunded", funded_at=None, amount_minor=bad.amount_minor
    )
    assert (
        observe(ctx, recovered, now=bad.funded_at + timedelta(seconds=2))["state"]
        == "refunded"
    )
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
        assert db.get(StoreCreditUse, UUID(order["id"])).state == "released"
        assert (
            db.scalar(
                select(LedgerItem.id).where(LedgerItem.order_id == UUID(order["id"]))
            )
            is None
        )


def test_expiry_cleanup_and_cancellation_do_not_invert_audit_parent_locks(
    credited, monkeypatch
):
    from threading import Event

    ctx, _ = credited
    order = new_order(credited)
    monkeypatch.setattr(
        credit, "utcnow", lambda: order["expires_at"] + timedelta(seconds=1)
    )
    started = Event()
    original = credit.audit

    def audit(db, use, kind):
        if kind == "released":
            started.set()
        return original(db, use, kind)

    monkeypatch.setattr(credit, "audit", audit)

    def expire():
        with ctx[0].begin() as db:
            return credit.balance(db, ctx[2], ctx[3])["available_minor"]

    with ThreadPoolExecutor(max_workers=1) as pool:
        with ctx[0].begin() as db:
            # Native cancellation takes the order lock before the credit lock.
            db.scalar(
                select(CheckoutOrder)
                .where(CheckoutOrder.id == UUID(order["id"]))
                .with_for_update()
            )
            result = pool.submit(expire)
            assert started.wait(timeout=5)
            # Expiry already owns the credit lock. Its audit FK must not wait
            # on this order; it references the credit-use row instead.
            credit.lock(db, ctx[2])
            orders.cancel(db, ctx[2], UUID(order["id"]))
        assert result.result(timeout=5) == 20000
    with ctx[0].begin() as db:
        assert credit.balance(db, ctx[2], ctx[3])["available_minor"] == 20000
