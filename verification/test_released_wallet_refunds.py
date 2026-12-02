"""Real approved-case cash after release; original receipts and collected revenue stay intact."""

# ruff: noqa: F401,F811
import asyncio
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from api.infrastructure import payluk_application
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.buyer_wallet import (
    funding,
    funding_runner,
    refunds,
    released,
)
from api.modules.buyer_wallet import (
    service as wallet,
)
from api.modules.buyer_wallet.funding_models import FundingObservation, RefundFunding
from api.modules.buyer_wallet.models import (
    WalletCredit,
    WalletObservation,
    WalletRefund,
)
from api.modules.commerce import (
    disputes,
    ledger,
    orders,
    refund_fees,
    refund_plans,
    seller_obligations,
)
from api.modules.commerce.after_sales_models import AfterSaleSettlement
from api.modules.commerce.ledger_models import LedgerItem, LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.refund_fee_models import (
    CommissionCollection,
    RefundFeeConsent,
)
from api.v1.app.user.models.user_model import User
from verification.test_mutual_resolutions import accept, propose
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import API as CaptureAPI
from verification.test_payluk_order_bindings import bind, escrow_purpose
from verification.test_payment_stock_coordination import (
    begin,
    buyer_cart,
    catalog,
    chat,
    evidence,
    identity,
    observe,
    prepared,
    quote,
    scenario,
    work,
)
from verification.test_refund_funding import API, confirm, finish, prepare, step
from verification.test_store_credit import capture, new_order
from verification.test_store_credit import fee_case as case

pytestmark = pytest.mark.integration


def available_source(ctx, cfg, ids):
    source = new_order((ctx, None), amount=0)
    aid = begin(ctx, source, quote(source).model_copy(update={"provider": "payluk"}))
    line = source["snapshot"]["items"][0]
    record = CanonicalRecord(
        dict(
            id=uuid4().hex[:24],
            paymentToken="PY_" + uuid4().hex[:12],
            purpose=escrow_purpose(
                SimpleNamespace(
                    reference=source["reference"], snapshot=source["snapshot"]
                )
            ),
            isSeller=True,
            whoPays="seller",
            settlementType="STANDARD",
            totalQuantity=1,
            maxDelivery=7,
            deliveryTimeline="days",
            state="AWAITING_PAYMENT",
            status="PENDING",
            amount=Decimal(line["total_minor"]) / 100,
            additionalFee=0,
            fee=0,
        )
    )
    bind((ctx, aid, record, cfg, ids))
    observe(ctx, evidence(ctx, aid))
    with ctx[0].begin() as db:
        item = db.scalar(select(LedgerItem).where(LedgerItem.attempt_id == aid))
        ledger.transfer(
            db,
            ctx[3],
            item.id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id="synthetic-released-source",
                authority_kind="receipt_confirmed",
                source="seller_held",
                target="seller_available",
                amount_minor=ledger.item_balances(db, item.id)["seller_held"],
            ),
        )
        return aid, item.id


@pytest.fixture(autouse=True)
def enabled_returns(buyer_cart, monkeypatch, request):
    from api.modules.commerce import return_policy

    ctx, _ = buyer_cart
    parameters = getattr(
        request.node, "callspec", SimpleNamespace(params={})
    ).params.get("released_refund", {})
    if isinstance(parameters, dict) and parameters.get("purchased"):
        import verification.test_checkout_orders as checkout_fixture
        from verification.test_marketplace_cart import body

        monkeypatch.setattr(
            checkout_fixture,
            "body",
            lambda ctx: body(ctx, quantity=parameters["purchased"]),
        )
    with ctx[0].begin() as db:
        return_policy.update(
            db,
            db.get(User, ctx[1]),
            return_policy.Update(
                client_id=uuid4(), expected_revision=0, change_of_mind_enabled=True
            ),
        )


@pytest.fixture
def released_refund(capture, monkeypatch, request):
    parameter = getattr(request, "param", 50000)
    outcome = (
        parameter.get("outcome", "refund_without_return")
        if isinstance(parameter, dict)
        else "refund_without_return"
    )
    withdrawn = (
        parameter.get("withdrawn", False) if isinstance(parameter, dict) else False
    )
    source_count = parameter.get("sources", 1) if isinstance(parameter, dict) else 1
    reason_override = parameter.get("reason") if isinstance(parameter, dict) else None
    claim_quantity = parameter.get("claim") if isinstance(parameter, dict) else None
    extra_available = (
        parameter.get("available", True) if isinstance(parameter, dict) else True
    )
    if isinstance(parameter, dict):
        parameter = parameter["collected"]
    collected, reason = (
        parameter if isinstance(parameter, tuple) else (parameter, "incorrect")
    )
    reason = reason_override or reason
    ctx, aid, _, _, ids = capture
    cfg, at = verified(capture)
    cfg = cfg.model_copy(update={"PAYLUK_STAGING_BUYER_WALLET_ENABLED": True})
    clock = SimpleNamespace(now=at + timedelta(seconds=30))
    for module in (released, refunds, funding, funding_runner, refund_plans):
        monkeypatch.setattr(module, "utcnow", lambda: clock.now)
    escrow = CaptureAPI(capture).escrow_data.copy()
    escrow.update(status="COMPLETED", state="CLOSED")
    with ctx[0].begin() as db:
        payluk_application.apply_capture(db, ctx[2], aid, config=cfg, now=at)
        order = db.get(CheckoutOrder, db.get(PaymentAttempt, aid).order_id)
        item = db.scalar(select(LedgerItem).where(LedgerItem.attempt_id == aid))
        oid, iid = order.id, item.id
        paid_view = orders.output(order, db=db)
    from verification.test_fulfilment_lifecycle import perform
    from verification.test_order_fulfilment import act, packing

    paid = (ctx, paid_view, aid, SimpleNamespace(funded_at=at), iid)
    act(paid, packing(), now=at + timedelta(seconds=1))
    perform(paid, "ready", merchant=True, now=at + timedelta(seconds=2))
    perform(paid, "notice", now=at + timedelta(seconds=3))
    issued = perform(paid, "code", now=at + timedelta(seconds=4))
    perform(
        paid,
        "handover",
        merchant=True,
        code=issued["code"],
        now=at + timedelta(seconds=5),
    )
    with ctx[0].begin() as db:
        order, item = db.get(CheckoutOrder, oid), db.get(LedgerItem, iid)
        ledger.transfer(
            db,
            ctx[3],
            iid,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id="synthetic-original-release",
                authority_kind="receipt_confirmed",
                source="seller_held",
                target="seller_available",
                amount_minor=item.seller_net_minor,
            ),
            now=at + timedelta(seconds=6),
        )
        if collected:
            fact = {
                "item_id": str(iid),
                "provider": "payluk",
                "reference": "synthetic-commission-" + uuid4().hex,
                "amount_minor": collected,
                "collected_at": at + timedelta(seconds=6),
            }
            refund_fees.record_collection(
                db,
                fact,
                authority=SimpleNamespace(verify=lambda db, f: f == fact),
                now=at + timedelta(seconds=6),
            )
        if withdrawn:
            ledger.post(
                db,
                db.get(PaymentAttempt, aid),
                order,
                kind="proceeds_transfer",
                key=ledger.source_key(
                    "synthetic", "verified_original_payout", uuid4().hex
                ),
                entries=[
                    (iid, "seller_available", item.seller_net_minor),
                    (None, "provider_clearing", -item.seller_net_minor),
                ],
                effective_at=at + timedelta(seconds=6),
                now=at + timedelta(seconds=6),
                provenance={"authority_kind": "synthetic_verified_completed_payout"},
            )
        opened = disputes.open_case(
            db,
            ctx[2],
            oid,
            disputes.OpenCase(
                client_id=uuid4(),
                reason=reason,
                return_declaration=disputes.ReturnDeclaration(
                    food=False, perishable_food=False, opened=False, used=False
                )
                if reason == "change_of_mind"
                else None,
                detail="Synthetic incorrect delivered item",
                items=[
                    {"item_id": iid, "quantity": claim_quantity or str(item.quantity)}
                ],
            ),
            now=at + timedelta(seconds=7),
        )
        order_view = orders.output(order, db=db)
    paid = (ctx, order_view, aid, SimpleNamespace(funded_at=at), iid)
    proposal = propose(paid, opened, outcome=outcome, now=at + timedelta(seconds=8))
    accept(paid, opened, proposal, now=at + timedelta(seconds=9))
    with ctx[0].begin() as db:
        if reason == "change_of_mind":
            plan = refund_plans.scope(
                db, db.get(CheckoutOrder, oid), "dispute", UUID(opened["id"])
            )
            if plan["eligible"] or plan.get("seller_funding_eligible"):
                refund_fees.consent(db, db.get(CheckoutOrder, oid), plan)
        refunds.prepare(db, db.get(CheckoutOrder, oid), cfg)
        row = db.scalar(select(WalletRefund).where(WalletRefund.order_id == oid))
        rid, reference, amount = (
            (row.id, row.reference, row.expected_minor) if row else (None, None, 0)
        )
    extra_sources = (
        [available_source(ctx, cfg, ids) for _ in range(source_count)]
        if extra_available
        else []
    )
    source_aid, source_item = extra_sources[0] if extra_sources else (None, None)
    s = SimpleNamespace(
        ctx=ctx,
        cfg=cfg,
        clock=clock,
        refund_id=rid,
        reference=reference,
        order_id=oid,
        item_id=iid,
        source_item=source_item,
        collected=collected,
        escrow=escrow,
        amount=amount,
        case_id=UUID(opened["id"]),
        extra_items=[iid for _, iid in extra_sources],
    )
    try:
        yield s
    finally:
        with ctx[0].begin() as db:
            funds = list(
                db.scalars(
                    select(RefundFunding.id).where(RefundFunding.refund_id == rid)
                )
            )
            if funds:
                db.execute(
                    delete(FundingObservation).where(
                        FundingObservation.funding_id.in_(funds)
                    )
                )
                for model in (PersistedDeadline, OutboxEvent):
                    db.execute(
                        delete(model).where(
                            model.refs["funding_id"].astext.in_([str(i) for i in funds])
                        )
                    )
                db.execute(delete(RefundFunding).where(RefundFunding.id.in_(funds)))
            if rid is not None:
                db.execute(
                    delete(WalletObservation).where(WalletObservation.refund_id == rid)
                )
            db.execute(delete(WalletCredit).where(WalletCredit.refund_id == rid))
            db.execute(delete(WalletRefund).where(WalletRefund.id == rid))
            for model in (PersistedDeadline, OutboxEvent):
                db.execute(
                    delete(model).where(model.refs["refund_id"].astext == str(rid))
                )
            db.execute(delete(RefundFeeConsent).where(RefundFeeConsent.order_id == oid))
            db.execute(
                delete(CommissionCollection).where(CommissionCollection.item_id == iid)
            )
            db.execute(
                delete(PaylukEscrowDispatch).where(
                    PaylukEscrowDispatch.attempt_id.in_(
                        [aid for aid, _ in extra_sources]
                    )
                )
            )
            db.execute(
                delete(PaylukOrderBinding).where(
                    PaylukOrderBinding.attempt_id.in_([aid for aid, _ in extra_sources])
                )
            )


class ReleaseAPI:
    def __init__(self, s):
        self.s = s
        self.calls = []
        self.wrong_credit = False

    async def escrow(self, *args, **kwargs):
        self.calls.append("escrow")
        return CanonicalRecord(self.s.escrow.copy())

    async def escrow_credit(self, *args, **kwargs):
        self.calls.append("seller_credit")
        return CanonicalRecord(
            {
                "id": "d" * 24,
                "transactionType": "escrow",
                "creditType": "credit",
                "status": "success",
                "currency": "NGN",
                "customerId": "c" * 24,
                "merchantId": 42,
                "environment": "test",
                "amount": Decimal(
                    int(Decimal(str(self.s.escrow["amount"])) * 100)
                    - 20000
                    - self.s.collected
                    - (1 if self.wrong_credit else 0)
                )
                / 100,
                "fee": 0,
                "escrowDetails": {
                    "paymentToken": self.s.escrow["paymentToken"],
                    "escrowId": self.s.escrow["id"],
                },
                "updatedAt": self.s.clock.now.isoformat(),
            }
        )

    async def dispute(self, *args, **kwargs):
        pytest.fail("A closed escrow must not be disputed again")

    async def refund(self, *args, **kwargs):
        pytest.fail("A closed escrow must not be refunded again")


def read_release(s, api=None):
    api = api or ReleaseAPI(s)
    for _ in range(2):
        with s.ctx[0].begin() as db:
            b = db.get(PaylukAPIBudget, 42)
            if b:
                b.next_at = s.clock.now - timedelta(seconds=1)
                b.lease_id = b.lease_until = None
        asyncio.run(refunds.run(s.ctx[0], s.refund_id, s.cfg, api=api))
    return api


def request_funding(s):
    with s.ctx[0].begin() as db:
        row = funding.request(
            db, db.get(User, s.ctx[1]), s.reference, uuid4(), s.amount, s.cfg
        )
        return row.id


@pytest.mark.parametrize("released_refund", [0, 50000], indirect=True)
def test_protected_refund_uses_original_money_then_exact_shortfall(released_refund):
    s = released_refund
    release = read_release(s)
    assert release.calls == ["escrow", "seller_credit"]
    with s.ctx[0]() as db:
        refund = db.get(WalletRefund, s.refund_id)
        assert refund.state == "partial" and refund.reason == released.REASON
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
        assert (
            refund.plan["items"][0]["commission_reversal_minor"] == 50000 - s.collected
        )
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    with s.ctx[0]() as db:
        from api.modules.commerce import shipments

        source = db.get(LedgerItem, s.source_item)
        assert ledger.item_balances(db, source.id)["seller_available"] == 950000
        assert (
            shipments.paid_scope(db, db.get(CheckoutOrder, source.order_id)) is not None
        )
        assert (
            sum(
                x[2]
                for x in released.original_sources(
                    db, db.get(WalletRefund, s.refund_id)
                )
            )
            == 980000 - s.collected
        )
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        row = db.get(RefundFunding, ident)
        assert row.state == "credited", row.reason
        assert row.funding_kind == "post_release"
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 1000000
        assert wallet.totals(db, s.ctx[2], s.cfg)["refund_pending_minor"] == 0
        assert (
            db.scalar(
                select(WalletCredit.id).where(WalletCredit.refund_id == s.refund_id)
            )
            is None
        )
        balances = ledger.item_balances(db, s.item_id)
        assert balances["seller_disputed"] == balances["seller_processing"] == 0
        from api.modules.commerce.refund_execution import balance

        assert balance(db, s.item_id, "commission_pending") == s.collected
        expected_extra = 20000 + s.collected
        assert (
            ledger.item_balances(db, s.source_item)["seller_available"]
            == 950000 - expected_extra
        )
        assert refund_fees.collected(db, s.item_id) == s.collected
        assert not seller_obligations.assess(db, s.ctx[3], s.ctx[1])[
            "refund_obligations_block_payout"
        ]
        assert (
            db.scalar(
                select(func.count())
                .select_from(AfterSaleSettlement)
                .where(AfterSaleSettlement.order_id == s.order_id)
            )
            == 1
        )
    calls = list(api.calls)
    finish(s, ident, api)
    assert api.calls == calls


@pytest.mark.parametrize(
    "released_refund", [(0, "change_of_mind"), (50000, "change_of_mind")], indirect=True
)
def test_voluntary_return_keeps_disclosed_original_fees(released_refund):
    s = released_refund
    read_release(s)
    assert s.amount == 980000 - s.collected
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        row = db.get(RefundFunding, ident)
        assert row.state == "credited", row.reason
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == s.amount
        assert ledger.item_balances(db, s.source_item)["seller_available"] == 950000
        assert refund_fees.collected(db, s.item_id) == s.collected


def test_closed_escrow_without_matching_seller_money_is_not_funding_authority(
    released_refund,
):
    s = released_refund
    api = ReleaseAPI(s)
    api.wrong_credit = True
    read_release(s, api)
    with s.ctx[0]() as db:
        assert db.get(WalletRefund, s.refund_id).state == "review"
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
    with pytest.raises(HTTPException):
        request_funding(s)


@pytest.mark.parametrize(
    "released_refund", [{"collected": 50000, "available": False}], indirect=True
)
def test_insufficient_extra_proceeds_preserves_the_full_buyer_entitlement(
    released_refund,
):
    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    with pytest.raises(HTTPException):
        confirm(s, ident)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "quoted"
        assert ledger.item_balances(db, s.item_id)["seller_disputed"] == 930000
        assert ledger.item_balances(db, s.item_id)["seller_processing"] == 0
        assert wallet.totals(db, s.ctx[2], s.cfg)["refund_pending_minor"] == 1000000
    assert "execute" not in api.calls


@pytest.mark.parametrize("released_refund", [0, 50000], indirect=True)
def test_failed_transfer_restores_its_original_accounts_once(released_refund):
    from api.modules.commerce.refund_execution import balance

    s = released_refund
    read_release(s)
    before = None
    with s.ctx[0]() as db:
        before = (
            ledger.item_balances(db, s.item_id),
            balance(db, s.item_id, "commission_pending"),
            ledger.item_balances(db, s.source_item),
        )
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    for _ in range(4):
        step(s, ident, api)
    api.status = "failed"
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "failed"
        assert (
            ledger.item_balances(db, s.item_id),
            balance(db, s.item_id, "commission_pending"),
            ledger.item_balances(db, s.source_item),
        ) == before
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
        assert seller_obligations.assess(db, s.ctx[3], s.ctx[1])[
            "refund_obligations_block_payout"
        ]
    assert api.calls.count("execute") == 1


@pytest.mark.parametrize("released_refund", [0], indirect=True)
def test_multiple_source_accounts_require_the_full_aggregate_reservation(
    released_refund,
):
    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    with s.ctx[0].begin() as db:
        item = db.get(LedgerItem, s.item_id)
        # Synthetic adverse accounting observation after consent: each individual
        # source share still fits, while the aggregate reservation no longer fits.
        ledger.post(
            db,
            db.get(PaymentAttempt, item.attempt_id),
            db.get(CheckoutOrder, item.order_id),
            kind="proceeds_transfer",
            key=ledger.source_key("synthetic", "reservation_changed", uuid4().hex),
            entries=[
                (item.id, "seller_processing", 40000),
                (item.id, "seller_held", -40000),
            ],
            effective_at=s.clock.now,
            now=s.clock.now,
            provenance={"authority_kind": "synthetic_test_observation"},
        )
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "review"
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
    assert "execute" not in api.calls


def test_release_evidence_is_frozen_in_confirmation_and_rollback_guard(released_refund):
    import importlib

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    s = released_refund
    read_release(s)
    ident = request_funding(s)
    with s.ctx[0].begin() as db:
        for patch in (
            {"funding_kind": "original_fee", "release_fingerprint": None},
            {"release_fingerprint": "0" * 64},
        ):
            with pytest.raises(DBAPIError), db.begin_nested():
                db.execute(
                    update(RefundFunding)
                    .where(RefundFunding.id == ident)
                    .values(**patch)
                )
        module = importlib.import_module(
            "api.v1.database.migrations.versions.c02c20261126c_released_refunds"
        )
        with pytest.raises(DBAPIError), db.begin_nested():
            with Operations.context(MigrationContext.configure(db.connection())):
                module.downgrade()


@pytest.mark.parametrize(
    "released_refund",
    [{"collected": 100000, "available": False, "purchased": "2", "claim": "1"}],
    indirect=True,
)
def test_partial_quantity_refund_after_full_release_preserves_the_other_item(
    released_refund,
):
    from api.modules.commerce.after_sales_settlement import retired
    from api.modules.commerce.refund_execution import balance

    s = released_refund
    read_release(s)
    assert s.amount == 1000000
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "credited"
        assert retired(db, s.item_id) == Decimal("1")
        assert db.get(LedgerItem, s.item_id).quantity == Decimal("2")
        assert ledger.item_balances(db, s.item_id)["seller_available"] == 880000
        assert balance(db, s.item_id, "commission_pending") == 100000
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 1000000


def test_private_api_marks_funding_ready_only_after_release_verification(
    released_refund, monkeypatch
):
    from fastapi import Response

    from api.modules.buyer_wallet import funding_http

    s = released_refund
    monkeypatch.setattr(funding_http, "settings", s.cfg)
    with s.ctx[0]() as db:
        response = Response()
        pending = funding_http.overview(response, db.get(User, s.ctx[1]), db)
        assert pending["items"][0]["verification_state"] == "queued"
        assert pending["items"][0]["ready_for_funding"] is False
        assert response.headers["cache-control"] == "no-store, private"
    read_release(s)
    with s.ctx[0]() as db:
        result = funding_http.overview(Response(), db.get(User, s.ctx[1]), db)
        assert result["items"][0]["ready_for_funding"] is True
        assert "buyer_customer_id" not in result["items"][0]


def test_changed_release_evidence_cannot_authorize_the_old_fee_quote(released_refund):
    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    with s.ctx[0].begin() as db:
        refund = db.get(WalletRefund, s.refund_id)
        _, data = released.observation(db, refund, "released_credit", s.cfg)
        data["amount"] += Decimal("0.01")
        wallet.retain_observation(db, refund, "released_credit", data, s.cfg)
    with pytest.raises(HTTPException):
        confirm(s, ident)
    assert "execute" not in api.calls
    with s.ctx[0]() as db:
        assert ledger.item_balances(db, s.item_id)["seller_processing"] == 0


@pytest.mark.parametrize("wallet_hold", [False, True])
def test_transfer_progress_and_later_wallet_holds_use_compatible_buyer_locks(
    released_refund, wallet_hold
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    s = released_refund
    read_release(s)
    ident = request_funding(s)
    acquired, release = Event(), Event()

    def bank_transaction():
        with s.ctx[0].begin() as db:
            wallet.owner(db, s.ctx[2], historical=True)
            acquired.set()
            assert release.wait(10)

    with ThreadPoolExecutor(1) as executor:
        other = executor.submit(bank_transaction)
        try:
            assert acquired.wait(5)
            with s.ctx[0].begin() as db:
                db.execute(text("SET LOCAL lock_timeout='750ms'"))
                if wallet_hold:
                    with pytest.raises(DBAPIError), db.begin_nested():
                        funding_runner.locked(db, ident, wallet=True)
                else:
                    assert funding_runner.locked(db, ident).id == ident
        finally:
            release.set()
            other.result(timeout=10)


@pytest.fixture
def original_fee_refund(request):
    # Use the existing genuine held-escrow fee-shortfall fixture for upgrade
    # compatibility, without replacing any financial or provider authority.
    return request.getfixturevalue("funded_refund")


# Register its fixture dependencies; these are not additional test accounts in production.
from verification.test_refund_funding import funded_refund, shortfall  # noqa: E402,F401


def test_migration_preserves_an_existing_original_fee_quote(original_fee_refund):
    import importlib
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from verification.test_refund_funding import request as request_original

    s = original_fee_refund
    ident = request_original(s)
    api = API(s)
    prepare(s, ident, api)
    module = importlib.import_module(
        "api.v1.database.migrations.versions.c02c20261126c_released_refunds"
    )
    with s.ctx[0].begin() as db:
        before = db.get(RefundFunding, ident).quote_version
        with Operations.context(MigrationContext.configure(db.connection())):
            module.downgrade()
            module.upgrade()
        db.expire_all()
        row = db.get(RefundFunding, ident)
        assert row.funding_kind == "original_fee" and row.release_fingerprint is None
        assert row.quote_version == funding.version(row) == before
    confirm(s, ident)


@pytest.mark.parametrize(
    "released_refund",
    [
        {"collected": 50000, "withdrawn": True, "sources": 2},
        {
            "collected": 50000,
            "withdrawn": True,
            "sources": 2,
            "reason": "change_of_mind",
        },
    ],
    indirect=True,
)
def test_other_proceeds_can_finance_an_approved_withdrawn_sale(released_refund):
    from api.modules.commerce.dispute_models import DisputeCase

    s = released_refund
    with s.ctx[0]() as db:
        refund = db.get(WalletRefund, s.refund_id)
        assert refund.plan["eligible"] is False
        assert refund.plan["seller_funding_eligible"] is True
        assert disputes.view(
            db, db.get(DisputeCase, s.case_id), messages=False, now=s.clock.now
        )["financial_review_required"]
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    with s.ctx[0]() as db:
        assert disputes.view(
            db, db.get(DisputeCase, s.case_id), messages=False, now=s.clock.now
        )["financial_review_required"]
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
    finish(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "credited"
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == s.amount
        assert not disputes.view(
            db, db.get(DisputeCase, s.case_id), messages=False, now=s.clock.now
        )["financial_review_required"]
        assert (
            sum(ledger.item_balances(db, i)["seller_available"] for i in s.extra_items)
            == 1900000 - s.amount
        )
        assert ledger.item_balances(db, s.item_id)["seller_available"] == 0
        assert refund_fees.collected(db, s.item_id) == 50000


@pytest.mark.parametrize(
    "released_refund",
    [
        {
            "collected": 50000,
            "withdrawn": True,
            "sources": 2,
            "outcome": "return_for_refund",
        }
    ],
    indirect=True,
)
def test_financing_does_not_waive_an_unfulfilled_physical_return(released_refund):
    s = released_refund
    assert s.refund_id is None
    with s.ctx[0]() as db:
        plan = refund_plans.scope(
            db, db.get(CheckoutOrder, s.order_id), "dispute", s.case_id, now=s.clock.now
        )
        assert not plan["eligible"] and not plan.get("seller_funding_eligible")
        assert "return_condition_pending" in plan["blockers"]


@pytest.mark.parametrize(
    "released_refund",
    [{"collected": 50000, "withdrawn": True, "sources": 2}],
    indirect=True,
)
@pytest.mark.parametrize("after_confirmation", [False, True])
def test_financing_never_overrides_a_new_financial_hold(
    released_refund, after_confirmation, monkeypatch
):
    from api.modules.commerce import finance_cases
    from api.modules.buyer_wallet import funding_http
    from fastapi import Response

    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    if after_confirmation:
        confirm(s, ident)
    with s.ctx[0].begin() as db:
        refund = db.get(WalletRefund, s.refund_id)
        finance_cases.open_case(
            db,
            "settlement",
            refund.attempt_id,
            "synthetic_financing_hold",
            financial_hold=True,
            now=s.clock.now,
        )
    if after_confirmation:
        step(s, ident, api)
        with s.ctx[0]() as db:
            assert db.get(RefundFunding, ident).state == "review"
            assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
    else:
        with pytest.raises(HTTPException):
            confirm(s, ident)
        monkeypatch.setattr(funding_http, "settings", s.cfg)
        with s.ctx[0]() as db:
            view = funding_http.overview(Response(), db.get(User, s.ctx[1]), db)[
                "items"
            ][0]
            assert not view["ready_for_funding"]
            assert not view["funding"]["confirmation_required"]
    assert "execute" not in api.calls


@pytest.mark.parametrize(
    "released_refund",
    [{"collected": 50000, "withdrawn": True, "sources": 2}],
    indirect=True,
)
def test_a_fresh_support_request_blocks_financing_until_resolved(released_refund):
    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    with s.ctx[0].begin() as db:
        disputes.escalate(
            db,
            db.get(User, s.ctx[2]),
            s.order_id,
            s.case_id,
            disputes.Command(client_id=uuid4()),
            now=s.clock.now,
        )
        plan = refund_plans.scope(
            db, db.get(CheckoutOrder, s.order_id), "dispute", s.case_id, now=s.clock.now
        )
        assert not plan.get("seller_funding_eligible")
        assert "awaiting_support" in plan["blockers"]
    with pytest.raises(HTTPException):
        confirm(s, ident)
    assert "execute" not in api.calls


@pytest.mark.parametrize(
    "released_refund",
    [{"collected": 50000, "withdrawn": True, "sources": 2}],
    indirect=True,
)
def test_later_cash_reversal_restores_case_financial_review(released_refund):
    from api.modules.commerce.dispute_models import DisputeCase

    s = released_refund
    read_release(s)
    ident = request_funding(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    s.clock.now += timedelta(seconds=s.cfg.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS + 1)
    api.status = "reversed"
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert disputes.view(
            db, db.get(DisputeCase, s.case_id), messages=False, now=s.clock.now
        )["financial_review_required"]
        assert wallet.totals(db, s.ctx[2], s.cfg)["available_minor"] == 0
        assert (
            wallet.totals(db, s.ctx[2], s.cfg)["reconciliation_hold_minor"] == s.amount
        )


def test_paid_payluk_scope_uses_provider_request_policy(released_refund):
    from api.modules.commerce.receipts import uses_provider_release_request

    s = released_refund
    with s.ctx[0]() as db:
        assert uses_provider_release_request(db, s.order_id) is True
        assert uses_provider_release_request(db, uuid4()) is False
