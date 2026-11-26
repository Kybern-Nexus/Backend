"""Real PostgreSQL cash shortfalls, source reservations and no double debt recovery."""

# ruff: noqa: F401,F811
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.buyer_wallet import funding, funding_runner
from api.modules.buyer_wallet import service as wallet_service
from api.modules.buyer_wallet.funding_models import FundingObservation, RefundFunding
from api.modules.buyer_wallet.models import WalletCredit, WalletRefund
from api.modules.commerce import ledger, payouts, seller_obligations, store_credit
from api.modules.commerce.after_sales_models import (
    AfterSaleSettlement,
    RefundSupplement,
)
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem, LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.store_credit_models import StoreCredit
from api.v1.app.user.models.user_model import User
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
from verification.test_store_credit import (
    capture,
    new_order,
    shortfall,
)
from verification.test_store_credit import (
    fee_case as case,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def funded_refund(shortfall, monkeypatch):
    ctx, cfg, reference, oid, refund_id = shortfall
    clock = SimpleNamespace(now=utcnow() + timedelta(seconds=30))
    monkeypatch.setattr(funding, "utcnow", lambda: clock.now)
    monkeypatch.setattr(funding_runner, "utcnow", lambda: clock.now)
    # Another genuinely paid synthetic order supplies released seller proceeds.
    source = new_order((ctx, None), amount=0)
    attempt = begin(
        ctx, source, quote(source).model_copy(update={"provider": "payluk"})
    )
    with ctx[0]() as db:
        old = db.get(PaylukOrderBinding, db.get(WalletRefund, refund_id).attempt_id)
        ids = [old.buyer_binding_id, old.seller_binding_id]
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
    bind((ctx, attempt, record, cfg, ids))
    observe(ctx, evidence(ctx, attempt))
    with ctx[0].begin() as db:
        item = db.scalar(select(LedgerItem).where(LedgerItem.attempt_id == attempt))
        amount = ledger.item_balances(db, item.id)["seller_held"]
        ledger.transfer(
            db,
            ctx[3],
            item.id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id="synthetic-verified-receipt",
                authority_kind="receipt_confirmed",
                source="seller_held",
                target="seller_available",
                amount_minor=amount,
            ),
        )
        source_item = item.id
    scope = SimpleNamespace(
        ctx=ctx,
        cfg=cfg,
        reference=reference,
        refund_id=refund_id,
        order_id=oid,
        source_item=source_item,
        clock=clock,
    )
    try:
        yield scope
    finally:
        with ctx[0].begin() as db:
            # The borrowed partial-refund fixture drives workers directly. Retire
            # its own unconsumed wakeups as well as this test's transfer wakeups;
            # otherwise later dispatcher tests inherit a synthetic due backlog.
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["refund_id"].astext == str(refund_id)
                )
            )
            funds = list(
                db.scalars(
                    select(RefundFunding.id).where(RefundFunding.refund_id == refund_id)
                )
            )
            if funds:
                db.execute(
                    delete(FundingObservation).where(
                        FundingObservation.funding_id.in_(funds)
                    )
                )
                db.execute(
                    delete(PersistedDeadline).where(
                        PersistedDeadline.refs["funding_id"].astext.in_(
                            [str(i) for i in funds]
                        )
                    )
                )
                db.execute(
                    delete(OutboxEvent).where(
                        OutboxEvent.refs["funding_id"].astext.in_(
                            [str(i) for i in funds]
                        )
                    )
                )
            db.execute(
                delete(RefundFunding).where(RefundFunding.refund_id == refund_id)
            )
            db.execute(
                delete(PaylukEscrowDispatch).where(
                    PaylukEscrowDispatch.attempt_id == attempt
                )
            )
            db.execute(
                delete(PaylukOrderBinding).where(
                    PaylukOrderBinding.attempt_id == attempt
                )
            )


class API:
    def __init__(self, s, fee=0):
        self.s = s
        self.fee = fee
        self.calls = []
        self.record = None
        self.status = "pending"
        self.lost_intent = False
        self.lost_execute = False
        self.wrong_credit = False

    async def customer(self, customer):
        self.calls.append("customer")
        return {
            "id": customer,
            "status": "active",
            "firstname": "Synthetic",
            "lastname": "Buyer",
            "phone": "08000000001",
        }

    async def verify_phone(self, customer, phone):
        self.calls.append("phone")
        return {"name": "Synthetic Buyer", "phone": phone}

    async def transfer_intent(self, customer, reference, amount, wallet):
        self.calls.append("intent")
        self.record = {
            "id": "1" * 24,
            "reference": reference,
            "amount": Decimal(amount) / 100,
            "fee": Decimal(self.fee) / 100,
            "currency": "NGN",
            "transactionType": "wallet_transfer",
            "creditType": "debit",
            "status": "pending",
            "customerId": customer,
            "walletDetails": wallet.copy(),
            "merchantId": 42,
            "environment": "test",
            "updatedAt": self.s.clock.now.isoformat(),
        }
        if self.lost_intent:
            raise TimeoutError()
        return self.record.copy()

    async def execute(self, *args):
        self.calls.append("execute")
        self.status = "success"
        if self.lost_execute:
            raise TimeoutError()
        return {"acknowledged": True}

    async def history(self, customer, reference):
        self.calls.append("history:" + customer[0])
        data = self.record.copy()
        data["status"] = self.status
        data["updatedAt"] = self.s.clock.now.isoformat()
        if customer == "b" * 24:
            data.update(
                id="2" * 24,
                creditType="credit",
                customerId=customer,
                fee=0,
                amount=Decimal("199.99") if self.wrong_credit else data["amount"],
            )
        return data


def request(s, client=None):
    with s.ctx[0].begin() as db:
        row = funding.request(
            db, db.get(User, s.ctx[1]), s.reference, client or uuid4(), 20000, s.cfg
        )
        return row.id


def step(s, ident, api):
    with s.ctx[0].begin() as db:
        b = db.get(PaylukAPIBudget, 42)
        if b:
            b.next_at = s.clock.now - timedelta(seconds=1)
            b.lease_id = b.lease_until = None
    asyncio.run(funding_runner.run(s.ctx[0], ident, s.cfg, api=api))


def prepare(s, ident, api):
    for _ in range(3):
        step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "quoted"


def confirm(s, ident):
    with s.ctx[0].begin() as db:
        row = db.get(RefundFunding, ident)
        funding.confirm(
            db, db.get(User, s.ctx[1]), row.reference, row.quote_version, True, s.cfg
        )


def finish(s, ident, api):
    for _ in range(6):
        step(s, ident, api)


def test_actual_cash_supplement_preserves_purchase_fee_and_settles_once(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        row = db.get(RefundFunding, ident)
        assert row.state == "credited", row.reason
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 1000000
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["refund_pending_minor"] == 0
        assert (
            db.scalar(
                select(WalletCredit.amount_minor).where(
                    WalletCredit.refund_id == s.refund_id
                )
            )
            == 980000
        )
        assert ledger.item_balances(db, s.source_item)["seller_available"] == 930000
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
        journals = db.scalar(select(func.count()).select_from(LedgerJournal))
    calls = list(api.calls)
    finish(s, ident, api)
    assert (
        api.calls == calls
        and api.calls.count("intent") == 1
        and api.calls.count("execute") == 1
    )
    with s.ctx[0]() as db:
        assert db.scalar(select(func.count()).select_from(LedgerJournal)) == journals


@pytest.mark.parametrize("lost", ["lost_intent", "lost_execute"])
def test_lost_write_acknowledgement_recovers_without_resending(funded_refund, lost):
    s = funded_refund
    ident = request(s)
    api = API(s)
    setattr(api, lost, True)
    if lost == "lost_intent":
        for _ in range(4):
            step(s, ident, api)
    else:
        prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "credited"
    assert api.calls.count("intent") == api.calls.count("execute") == 1


def test_wrong_buyer_credit_never_makes_cash_spendable(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    api.wrong_credit = True
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "review"
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 980000
        assert ledger.item_balances(db, s.source_item)["seller_processing"] == 20000
        assert seller_obligations.assess(db, s.ctx[3], s.ctx[1])[
            "refund_obligations_block_payout"
        ]


def test_fee_requires_exact_consent_and_reserves_gross(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s, fee=75)
    prepare(s, ident, api)
    with s.ctx[0].begin() as db:
        row = db.get(RefundFunding, ident)
        assert funding.dto(row)["total_debit_minor"] == 20075
        for version, acknowledged in [("0" * 64, True), (row.quote_version, False)]:
            with pytest.raises(HTTPException):
                funding.confirm(
                    db,
                    db.get(User, s.ctx[1]),
                    row.reference,
                    version,
                    acknowledged,
                    s.cfg,
                )
        assert ledger.item_balances(db, s.source_item)["seller_processing"] == 0
    confirm(s, ident)
    with s.ctx[0]() as db:
        assert ledger.item_balances(db, s.source_item)["seller_processing"] == 20075
    finish(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "credited"
        assert ledger.item_balances(db, s.source_item)["seller_available"] == 929925
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 1000000


def test_store_credit_and_cash_funding_are_mutually_exclusive(funded_refund):
    s = funded_refund
    ident = request(s)
    with s.ctx[0].begin() as db:
        with pytest.raises(HTTPException):
            store_credit.accept_shortfall(
                db, s.ctx[2], s.reference, acknowledged=True, expected_minor=20000
            )
    # An unconfirmed expired quote does not lock the buyer into cash indefinitely.
    s.clock.now += timedelta(minutes=11)
    step(s, ident, API(s))
    with s.ctx[0].begin() as db:
        grant = store_credit.accept_shortfall(
            db, s.ctx[2], s.reference, acknowledged=True, expected_minor=20000
        )
        assert grant.amount_minor == 20000
    with s.ctx[0].begin() as db:
        with pytest.raises(HTTPException):
            funding.request(
                db, db.get(User, s.ctx[1]), s.reference, uuid4(), 20000, s.cfg
            )


def test_failed_transfer_restores_reserved_proceeds_without_buyer_cash(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    for _ in range(4):
        step(s, ident, api)
    api.status = "failed"
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "failed"
        assert ledger.item_balances(db, s.source_item)["seller_processing"] == 0
        assert ledger.item_balances(db, s.source_item)["seller_available"] == 950000
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 980000
    assert api.calls.count("execute") == 1


def test_only_original_merchant_can_confirm_and_shortfall_cannot_change(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    with s.ctx[0].begin() as db:
        row = db.get(RefundFunding, ident)
        with pytest.raises(HTTPException):
            funding.confirm(
                db,
                db.get(User, s.ctx[2]),
                row.reference,
                row.quote_version,
                True,
                s.cfg,
            )
        with pytest.raises(HTTPException):
            funding.request(
                db, db.get(User, s.ctx[1]), s.reference, uuid4(), 19999, s.cfg
            )
    assert "execute" not in api.calls


def test_worker_sweep_recovers_lost_dispatch_and_consent_is_immutable(funded_refund):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    s = funded_refund
    ident = request(s)
    with s.ctx[0].begin() as db:
        assert funding_runner.sweep(db, s.cfg, now=s.clock.now) >= 1
    api = API(s)
    prepare(s, ident, api)
    for values in [{"fee_minor": 1}, {"amount_minor": 1}, {"context": "changed"}]:
        with s.ctx[0].begin() as db:
            with pytest.raises(DBAPIError), db.begin_nested():
                db.execute(
                    update(RefundFunding)
                    .where(RefundFunding.id == ident)
                    .values(**values)
                )
    confirm(s, ident)
    with s.ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(RefundFunding)
                .where(RefundFunding.id == ident)
                .values(allocations=[])
            )


def test_credit_acceptance_racing_cash_preparation_has_one_winner(funded_refund):
    from threading import Barrier

    s = funded_refund
    barrier = Barrier(2)

    def run(kind):
        barrier.wait()
        try:
            with s.ctx[0].begin() as db:
                if kind == "cash":
                    funding.request(
                        db, db.get(User, s.ctx[1]), s.reference, uuid4(), 20000, s.cfg
                    )
                else:
                    store_credit.accept_shortfall(
                        db,
                        s.ctx[2],
                        s.reference,
                        acknowledged=True,
                        expected_minor=20000,
                    )
            return kind
        except HTTPException:
            return "rejected"

    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(run, ["cash", "credit"]))
    assert results.count("rejected") == 1
    with s.ctx[0]() as db:
        count = db.scalar(
            select(func.count())
            .select_from(RefundFunding)
            .where(RefundFunding.refund_id == s.refund_id)
        )
        count += db.scalar(
            select(func.count())
            .select_from(StoreCredit)
            .where(StoreCredit.refund_id == s.refund_id)
        )
        assert count == 1


def test_sender_debit_without_buyer_receipt_keeps_cash_pending(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    for _ in range(5):
        step(s, ident, api)
    with s.ctx[0]() as db:
        row = db.get(RefundFunding, ident)
        assert row.phase == "buyer" and row.state != "credited"
        assert (
            wallet_service.totals(db, s.ctx[2], s.cfg)["refund_pending_minor"] == 20000
        )
        assert ledger.item_balances(db, s.source_item)["seller_processing"] == 20000
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "credited"


def test_later_provider_reversal_holds_cash_and_payout_without_repaying(funded_refund):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    s.clock.now += timedelta(seconds=s.cfg.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS + 1)
    api.status = "reversed"
    step(s, ident, api)
    with s.ctx[0]() as db:
        row = db.get(RefundFunding, ident)
        assert row.state == "credited" and row.reconciliation_required_at
        summary = wallet_service.totals(db, s.ctx[2], s.cfg)
        assert summary["available_minor"] == 980000
        assert summary["reconciliation_hold_minor"] == 20000
        assert seller_obligations.assess(db, s.ctx[3], s.ctx[1])[
            "refund_obligations_block_payout"
        ]
    with s.ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(RefundFunding)
                .where(RefundFunding.id == ident)
                .values(reconciliation_required_at=None)
            )
    finish(s, ident, api)
    assert api.calls.count("intent") == api.calls.count("execute") == 1


def test_successful_followup_alternates_customer_scoped_reads_only(funded_refund):
    s = funded_refund
    ident = request(s)
    api = API(s)
    prepare(s, ident, api)
    confirm(s, ident)
    finish(s, ident, api)
    for _ in range(2):
        s.clock.now += timedelta(
            seconds=s.cfg.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS + 1
        )
        step(s, ident, api)
    assert api.calls[-2:] == ["history:c", "history:b"]
    with s.ctx[0]() as db:
        assert not db.get(RefundFunding, ident).reconciliation_required_at
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 1000000


def test_cookie_http_csrf_strict_consent_and_private_listing(
    funded_refund, monkeypatch
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity import http as auth
    from api.infrastructure.identity import sessions
    from api.modules.buyer_wallet import funding_http as http
    from api.v1.database.db import get_db
    from api.v1.utils.config import settings

    s = funded_refund
    monkeypatch.setattr(http, "settings", s.cfg)
    monkeypatch.setattr(http, "enabled", lambda: True)
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(http.router)

    def database():
        with s.ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[http.limit] = lambda: None
    with s.ctx[0].begin() as db:
        seller = sessions.create(db, db.get(User, s.ctx[1]), settings)
        buyer = sessions.create(db, db.get(User, s.ctx[2]), settings)
    root = "/api/v1/commerce/refund-funding"
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get(root).status_code == 401
        cookie = sessions.cookie_names(settings)["access"]
        client.cookies.set(cookie, seller.access)
        result = client.get(root)
        assert (
            result.status_code == 200
            and result.headers["cache-control"] == "no-store, private"
        )
        assert result.json()["items"][0]["pending_minor"] == 20000
        body = {"client_id": str(uuid4()), "expected_minor": 20000}
        url = root + "/" + s.reference + "/quotes"
        assert client.post(url, json=body).status_code == 403
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": token}
        assert (
            client.post(
                url, json={**body, "buyer_id": str(s.ctx[2])}, headers=headers
            ).status_code
            == 422
        )
        prepared = client.post(url, json=body, headers=headers)
        assert prepared.status_code == 200, prepared.text
        public = prepared.json()
        assert "buyer_customer_id" not in public and "seller_customer_id" not in public
        ident = None
        with s.ctx[0]() as db:
            ident = db.scalar(
                select(RefundFunding.id).where(
                    RefundFunding.reference == public["reference"]
                )
            )
        api = API(s)
        prepare(s, ident, api)
        with s.ctx[0]() as db:
            version = db.get(RefundFunding, ident).quote_version
        target = root + "/" + public["reference"] + "/confirm"
        assert (
            client.post(
                target,
                json={"quote_version": version, "acknowledged": "true"},
                headers=headers,
            ).status_code
            == 422
        )
        confirmed = client.post(
            target,
            json={"quote_version": version, "acknowledged": True},
            headers=headers,
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["state"] == "confirmed"
        client.cookies.clear()
        client.cookies.set(cookie, buyer.access)
        assert client.get(root).status_code == 403


def test_populated_funding_migration_refuses_destructive_rollback(funded_refund):
    import importlib

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    s = funded_refund
    request(s)
    module = importlib.import_module(
        "api.v1.database.migrations.versions.c02b20261126b_refund_funding"
    )
    with s.ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            with Operations.context(MigrationContext.configure(db.connection())):
                module.downgrade()


def test_expired_unconfirmed_review_is_not_rewritten_or_resubmitted(funded_refund):
    s = funded_refund
    ident = request(s)
    with s.ctx[0].begin() as db:
        db.get(RefundFunding, ident).state = "review"
    s.clock.now += timedelta(minutes=11)
    assert request(s) == ident
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "review"


@pytest.mark.parametrize("prior_success", [False, True])
def test_ambiguous_failed_transfer_does_not_free_the_reservation(
    funded_refund, prior_success
):
    s = funded_refund
    ident = request(s)
    api = API(s, fee=0 if prior_success else 75)
    prepare(s, ident, api)
    confirm(s, ident)
    for _ in range(5 if prior_success else 4):
        step(s, ident, api)
    if prior_success:

        class UnavailableBuyer(API):
            async def history(self, customer, reference):
                raise TimeoutError()

        step(s, ident, UnavailableBuyer(s))
    api.status = "failed"
    step(s, ident, api)
    with s.ctx[0]() as db:
        assert db.get(RefundFunding, ident).state == "review"
        assert (
            ledger.item_balances(db, s.source_item)["seller_processing"]
            == 20000 + api.fee
        )
        assert wallet_service.totals(db, s.ctx[2], s.cfg)["available_minor"] == 980000
