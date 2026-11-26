"""Actual PostgreSQL reservations, consent and unknown-write recovery."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.buyer_wallet import contracts, runner, service
from api.modules.buyer_wallet.models import (
    WalletBank,
    WalletCredit,
    WalletObservation,
    WalletRefund,
    WalletWithdrawal,
)
from api.modules.commerce.payment_models import PaymentAttempt
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import API as CaptureAPI
from verification.test_payluk_capture_workflow import capture, step
from verification.test_payluk_order_bindings import (
    bind,
    buyer_cart,
    case,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def wallet(case):
    bind(case)
    ctx, attempt, record, cfg, ids = case
    cfg = cfg.model_copy(
        update={
            "PAYLUK_STAGING_BUYER_WALLET_ENABLED": True,
            "PAYLUK_STAGING_CAPTURE_ENABLED": True,
        }
    )
    with ctx[0].begin() as db:
        b = db.get(PaylukOrderBinding, attempt)
        refund = WalletRefund(
            id=uuid4(),
            reference="MR" + uuid4().hex[:28],
            order_id=db.get(PaymentAttempt, attempt).order_id,
            attempt_id=attempt,
            buyer_id=ctx[2],
            source_kind="dispute",
            source_id=uuid4(),
            source_version=str(uuid4()),
            plan={"items": []},
            expected_minor=1000000,
            credited_minor=980000,
            state="partial",
            phase="credit",
            credential_scope=b.credential_scope,
            context_digest=b.context_digest,
            reason="original_escrow_fee_pending",
        )
        db.add(refund)
        db.flush()
        credit = WalletCredit(
            refund_id=refund.id,
            buyer_id=ctx[2],
            binding_id=ids[0],
            environment="test",
            merchant_id=42,
            provider_id="e" * 24,
            amount_minor=980000,
            record_digest="0" * 64,
            encrypted_record="synthetic-test-proof",
            observed_at=utcnow(),
        )
        bank = WalletBank(
            id=uuid4(),
            buyer_id=ctx[2],
            binding_id=ids[0],
            client_id=uuid4(),
            fingerprint="1" * 64,
            credential_scope=b.credential_scope,
            state="confirmed",
            expires_at=utcnow() + timedelta(days=1),
            confirmed_at=utcnow(),
        )
        bank.ciphertext = seal(
            canonical(
                {
                    "accountName": "Synthetic Buyer",
                    "accountNumber": "0000000000",
                    "bankCode": "001",
                    "bankName": "Test bank",
                }
            ).encode(),
            service.bank_aad(bank),
            cfg,
        )
        db.add_all([credit, bank])
        db.flush()
        bank_id = bank.id
        db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id == 42))
    try:
        yield ctx, cfg, bank_id
    finally:
        with ctx[0].begin() as db:
            withdrawals = list(
                db.scalars(
                    select(WalletWithdrawal.id).where(
                        WalletWithdrawal.buyer_id == ctx[2]
                    )
                )
            )
            db.execute(
                delete(WalletObservation).where(
                    WalletObservation.withdrawal_id.in_(withdrawals)
                )
            )
            db.execute(
                delete(WalletWithdrawal).where(WalletWithdrawal.buyer_id == ctx[2])
            )
            db.execute(delete(WalletBank).where(WalletBank.buyer_id == ctx[2]))
            db.execute(delete(WalletCredit).where(WalletCredit.buyer_id == ctx[2]))
            db.execute(delete(WalletRefund).where(WalletRefund.buyer_id == ctx[2]))
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["withdrawal_id"].astext.in_(
                        [str(x) for x in withdrawals]
                    )
                )
            )
            db.execute(
                delete(OutboxEvent).where(
                    OutboxEvent.refs["withdrawal_id"].astext.in_(
                        [str(x) for x in withdrawals]
                    )
                )
            )


def request(wallet, amount=100000, command=None):
    ctx, cfg, bank = wallet
    with ctx[0].begin() as db:
        result = service.request_withdrawal(
            db,
            ctx[2],
            bank_id=bank,
            client_id=command or uuid4(),
            amount_minor=amount,
            config=cfg,
        )
        ident = db.scalar(
            select(WalletWithdrawal.id).where(
                WalletWithdrawal.reference == result["reference"]
            )
        )
    return ident, result


class API:
    def __init__(self, wallet, ident, *, timeout=False, status="pending", fee=1075):
        self.wallet, self.ident, self.timeout, self.status, self.fee = (
            wallet,
            ident,
            timeout,
            status,
            fee,
        )
        self.calls = []

    def fact(self):
        ctx, cfg, _ = self.wallet
        with ctx[0]() as db:
            row = db.get(WalletWithdrawal, self.ident)
            assert db.get(PaylukAPIBudget, 42).lease_id
            bank = service.bank_secret(db.get(WalletBank, row.bank_id), cfg)
            return {
                "id": "f" * 24,
                "reference": row.reference,
                "transactionType": "withdrawal",
                "creditType": "debit",
                "currency": "NGN",
                "amount": Decimal(row.amount_minor) / 100,
                "fee": Decimal(self.fee) / 100,
                "status": self.status,
                "updatedAt": utcnow().isoformat(),
                "withdrawalDetails": bank,
            }

    async def intent(self, *args):
        self.calls.append("intent")
        data = self.fact()
        if self.timeout:
            raise TimeoutError()
        return data

    async def execute(self, *args):
        self.calls.append("execute")
        if self.timeout:
            raise TimeoutError()
        return self.fact()

    async def history(self, *args):
        self.calls.append("history")
        return self.fact()


def run(wallet, ident, api):
    ctx, cfg, _ = wallet
    # Advance only the test account's budget; no real sleeps/provider requests.
    with ctx[0].begin() as db:
        budget = db.get(PaylukAPIBudget, 42)
        if budget:
            budget.next_at = utcnow() - timedelta(seconds=1)
            budget.lease_id = budget.lease_until = None
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=ctx[0].kw["bind"], expire_on_commit=True)
    asyncio.run(runner.run(factory, ident, cfg, api=api))


def test_populated_wallet_prevents_destructive_downgrade(wallet):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    path = (
        Path(__file__).resolve().parents[1]
        / "api/v1/database/migrations/versions/c03j20261118j_buyer_wallet.py"
    )
    spec = importlib.util.spec_from_file_location("wallet_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with wallet[0][0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            with Operations.context(MigrationContext.configure(db.connection())):
                module.downgrade()


def test_only_actual_credit_is_available_and_original_fee_stays_pending(wallet):
    ctx, cfg, _ = wallet
    with ctx[0]() as db:
        totals = service.totals(db, ctx[2], cfg)
        assert (
            totals["available_minor"] == 980000
            and totals["refund_pending_minor"] == 20000
        )
        assert totals["minimum_bank_amount_minor"] == 100000


def test_order_keeps_wallet_link_available_while_refund_blocks_paid_scope(
    wallet, monkeypatch
):
    import api.v1.utils.config as configuration
    from api.modules.commerce.after_sales_http import overview
    from api.v1.app.user.models.user_model import User

    ctx, cfg, _ = wallet
    monkeypatch.setattr(configuration, "settings", cfg)
    with ctx[0]() as db:
        row = db.scalar(select(WalletRefund).where(WalletRefund.buyer_id == ctx[2]))
        result = overview(db, db.get(User, ctx[2]), row.order_id)
        assert result["wallet_refunds_available"]
        assert result["wallet_refunds"][0]["credited_minor"] == 980000
        assert result["wallet_refunds"][0]["pending_minor"] == 20000


def test_quote_reserves_unknown_fee_and_does_not_execute(wallet):
    ctx, cfg, _ = wallet
    ident, result = request(wallet)
    with ctx[0].begin() as db:
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 0
        with pytest.raises(HTTPException):
            service.request_withdrawal(
                db,
                ctx[2],
                bank_id=wallet[2],
                client_id=uuid4(),
                amount_minor=100000,
                config=cfg,
            )
    api = API(wallet, ident)
    run(wallet, ident, api)
    assert api.calls == ["intent"]
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "quoted" and row.reserved_minor == 101075
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 878925


def test_unknown_quote_is_read_not_created_again(wallet):
    ident, _ = request(wallet)
    api = API(wallet, ident, timeout=True)
    run(wallet, ident, api)
    api.timeout = False
    run(wallet, ident, api)
    assert api.calls == ["intent", "history"]
    with wallet[0][0]() as db:
        assert db.get(WalletWithdrawal, ident).state == "quoted"


def test_exact_consent_required_and_timeout_never_reexecutes(wallet):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    api = API(wallet, ident)
    run(wallet, ident, api)
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        version = row.quote_version
        with pytest.raises(HTTPException):
            service.confirm(
                db,
                ctx[1],
                row.reference,
                client_id=uuid4(),
                version=version,
                acknowledged=True,
                config=cfg,
            )
        with pytest.raises(HTTPException):
            service.confirm(
                db,
                ctx[2],
                row.reference,
                client_id=uuid4(),
                version="0" * 64,
                acknowledged=True,
                config=cfg,
            )
        service.confirm(
            db,
            ctx[2],
            row.reference,
            client_id=uuid4(),
            version=version,
            acknowledged=True,
            config=cfg,
        )
    api.timeout = True
    run(wallet, ident, api)
    api.timeout = False
    api.status = "success"
    run(wallet, ident, api)
    run(wallet, ident, api)
    assert api.calls == ["intent", "execute", "history", "history"]
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "succeeded" and row.paid_at
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 878925


def test_expired_quote_frees_only_unsubmitted_reservation(wallet):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    run(wallet, ident, API(wallet, ident))
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.owner(db, ctx[2])
        service.expire_quotes(db, ctx[2], now=row.expires_at + timedelta(seconds=1))
        assert (
            row.state == "expired"
            and service.totals(db, ctx[2], cfg)["available_minor"] == 980000
        )


def test_unconfirmed_unknown_quote_can_expire_without_locking_small_refund_forever(
    wallet,
):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    run(wallet, ident, API(wallet, ident, timeout=True))
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        assert (
            row.state == "quote_unknown"
            and row.confirmed_at is None
            and row.submitted_at is None
        )
        service.owner(db, ctx[2])
        service.expire_quotes(db, ctx[2], now=row.expires_at + timedelta(seconds=1))
        assert (
            row.state == "expired"
            and service.totals(db, ctx[2], cfg)["available_minor"] == 980000
        )


def test_confirmed_unknown_payout_cannot_be_expired_to_reuse_funds(wallet):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    api = API(wallet, ident)
    run(wallet, ident, api)
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.confirm(
            db,
            ctx[2],
            row.reference,
            client_id=uuid4(),
            version=row.quote_version,
            acknowledged=True,
            config=cfg,
        )
    api.timeout = True
    run(wallet, ident, api)
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.owner(db, ctx[2])
        service.expire_quotes(db, ctx[2], now=row.expires_at + timedelta(hours=1))
        assert (
            row.state == "unknown"
            and service.totals(db, ctx[2], cfg)["available_minor"] == 878925
        )


def test_changed_fee_requires_review_and_preserves_reservation(wallet):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    api = API(wallet, ident)
    run(wallet, ident, api)
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.confirm(
            db,
            ctx[2],
            row.reference,
            client_id=uuid4(),
            version=row.quote_version,
            acknowledged=True,
            config=cfg,
        )
    run(wallet, ident, api)
    api.fee = 1076
    api.status = "success"
    run(wallet, ident, api)
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "review" and row.paid_at is None
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 878925


def test_canonical_late_reversal_restores_amount_and_fee_once(wallet):
    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    api = API(wallet, ident)
    run(wallet, ident, api)
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.confirm(
            db,
            ctx[2],
            row.reference,
            client_id=uuid4(),
            version=row.quote_version,
            acknowledged=True,
            config=cfg,
        )
    run(wallet, ident, api)
    api.status = "success"
    run(wallet, ident, api)
    api.status = "reversed"
    run(wallet, ident, api)
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "reversed" and row.paid_at
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 980000
        assert "quoted fee" in service.dto(row)["message"]
    calls = list(api.calls)
    run(wallet, ident, api)
    assert api.calls == calls
    with ctx[0]() as db:
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 980000


def test_database_rejects_mutating_a_consented_withdrawal(wallet):
    from sqlalchemy.exc import DBAPIError

    ctx, cfg, _ = wallet
    ident, _ = request(wallet)
    run(wallet, ident, API(wallet, ident))
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            row = db.get(WalletWithdrawal, ident)
            row.fee_minor += 1
            db.flush()


def test_parallel_quotes_cannot_reserve_the_same_funds(wallet):
    from concurrent.futures import ThreadPoolExecutor

    def attempt():
        try:
            request(wallet)
            return "reserved"
        except HTTPException:
            return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [
            "insufficient",
            "reserved",
        ]


@pytest.fixture
def approved_wallet_refund(capture, monkeypatch):
    from api.infrastructure.payluk_application import apply_capture
    from api.modules.buyer_wallet import refunds
    from api.modules.commerce import cancellations
    from api.modules.commerce.ledger_models import LedgerItem
    from api.modules.commerce.order_models import CheckoutOrder

    cfg, at = verified(capture)
    from api.modules.buyer_wallet import accounting

    monkeypatch.setattr(refunds, "utcnow", lambda: at + timedelta(seconds=2))
    monkeypatch.setattr(accounting, "utcnow", lambda: at + timedelta(seconds=2))
    cfg = cfg.model_copy(update={"PAYLUK_STAGING_BUYER_WALLET_ENABLED": True})
    ctx = capture[0]
    with ctx[0].begin() as db:
        apply_capture(db, ctx[2], capture[1], config=cfg, now=at)
        order = db.get(CheckoutOrder, db.get(PaymentAttempt, capture[1]).order_id)
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        cancellations.request(
            db,
            ctx[2],
            order.id,
            cancellations.Request(
                client_id=uuid4(),
                mode="cancel_now",
                reason="Synthetic full cancellation",
                items=[{"item_id": item.id, "quantity": str(item.quantity)}],
            ),
            now=at + timedelta(seconds=1),
        )
        assert refunds.prepare(db, order, cfg)
        ident = db.scalar(
            select(WalletRefund.id).where(WalletRefund.order_id == order.id)
        )
    try:
        yield ctx, cfg, ident, capture
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(WalletObservation).where(WalletObservation.refund_id == ident)
            )
            db.execute(delete(WalletCredit).where(WalletCredit.refund_id == ident))
            db.execute(delete(WalletRefund).where(WalletRefund.id == ident))
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["refund_id"].astext == str(ident)
                )
            )
            db.execute(
                delete(OutboxEvent).where(
                    OutboxEvent.refs["refund_id"].astext == str(ident)
                )
            )


class RefundAPI:
    def __init__(self, scope, *, timeout=False):
        self.scope = scope
        self.calls = []
        self.timeout = timeout
        self.data = CaptureAPI(scope[3]).escrow_data.copy()

    async def escrow(self, *args, **kwargs):
        from api.infrastructure.payluk_api import CanonicalRecord

        self.calls.append("read_escrow")
        return CanonicalRecord(self.data.copy())

    async def dispute(self, token, customer):
        self.calls.append(
            "buyer_dispute" if customer == "b" * 24 else "seller_response"
        )
        self.data["status"] = (
            "DISPUTED" if self.data["status"] == "ONGOING" else "INVESTIGATING"
        )
        if self.timeout:
            self.timeout = False
            raise TimeoutError()

    async def refund(self, *args):
        self.calls.append("resolve")
        self.data.update(status="REFUNDED", state="CLOSED")

    async def credit_candidates(self, *args):
        self.calls.append("read_credit")
        return {
            "id": "1" * 24,
            "transactionType": "escrow",
            "creditType": "credit",
            "status": "success",
            "currency": "NGN",
            "amount": self.data["amount"] + self.data["additionalFee"],
            "fee": self.data["fee"],
            "escrowDetails": {"paymentToken": self.data["paymentToken"]},
        }

    async def history_page(self, *args):
        credit = await self.credit_candidates()
        credit["reference"] = "refund-synthetic"
        return {
            "pagination": {"total": 1, "totalPages": 1, "isLastPage": True},
            "data": [credit],
        }

    async def history(self, *args):
        return await self.credit_candidates()


def run_refund(scope, api):
    from api.modules.buyer_wallet import refunds

    ctx, cfg, ident, _ = scope
    with ctx[0].begin() as db:
        budget = db.get(PaylukAPIBudget, 42)
        if budget:
            budget.next_at = utcnow() - timedelta(seconds=1)
            budget.lease_id = budget.lease_until = None
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=ctx[0].kw["bind"], expire_on_commit=True)
    asyncio.run(refunds.run(factory, ident, cfg, api=api))


def test_approved_full_refund_credits_wallet_without_bank_details(
    approved_wallet_refund,
):
    scope = approved_wallet_refund
    api = RefundAPI(scope)
    for _ in range(9):
        run_refund(scope, api)
    ctx, cfg, ident, _ = scope
    with ctx[0]() as db:
        row = db.get(WalletRefund, ident)
        assert row.state == "credited", row.reason
        credit = db.scalar(select(WalletCredit).where(WalletCredit.refund_id == ident))
        assert credit.journal_id and credit.amount_minor == row.expected_minor
        assert service.totals(db, ctx[2], cfg)["available_minor"] == row.expected_minor
        assert (
            db.scalar(select(WalletBank.id).where(WalletBank.buyer_id == ctx[2]))
            is None
        )
    assert api.calls.count("resolve") == 1
    assert (
        api.calls.count("buyer_dispute") == 1
        and api.calls.count("seller_response") == 1
    )


def test_unknown_dispute_write_is_inspected_without_resubmitting(
    approved_wallet_refund,
):
    scope = approved_wallet_refund
    api = RefundAPI(scope, timeout=True)
    for _ in range(9):
        run_refund(scope, api)
    with scope[0][0]() as db:
        assert db.get(WalletRefund, scope[2]).state == "credited"
    assert api.calls.count("buyer_dispute") == 1


def submitted_withdrawal(wallet):
    ident, _ = request(wallet)
    api = API(wallet, ident)
    run(wallet, ident, api)
    ctx, cfg, _ = wallet
    with ctx[0].begin() as db:
        row = db.get(WalletWithdrawal, ident)
        service.confirm(
            db,
            ctx[2],
            row.reference,
            client_id=uuid4(),
            version=row.quote_version,
            acknowledged=True,
            config=cfg,
        )
    run(wallet, ident, api)
    return ident, api


def test_canonical_failed_withdrawal_restores_principal_and_fee_once(wallet):
    ctx, cfg, _ = wallet
    ident, api = submitted_withdrawal(wallet)
    api.status = "failed"
    run(wallet, ident, api)
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "failed" and row.paid_at is None
        assert row.reserved_minor == 101075 and row.fee_minor == 1075
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 980000
        assert "quoted fee" in service.dto(row)["message"]
    before = list(api.calls)
    run(wallet, ident, api)
    assert api.calls == before


@pytest.mark.parametrize(
    "problem",
    [
        "missing_time",
        "stale",
        "future",
        "wrong_bank",
        "wrong_customer",
        "changed_fee",
        "without_success",
    ],
)
def test_unverified_reversal_keeps_full_wallet_reservation(wallet, problem):
    ctx, cfg, _ = wallet
    ident, api = submitted_withdrawal(wallet)
    if problem != "without_success":
        api.status = "success"
        run(wallet, ident, api)
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        paid_at = row.paid_at
    api.status = "reversed"
    original = api.fact

    def bad_record():
        data = original()
        if problem == "missing_time":
            data.pop("updatedAt")
        if problem == "stale":
            data["updatedAt"] = (paid_at - timedelta(microseconds=1)).isoformat()
        if problem == "future":
            data["updatedAt"] = (utcnow() + timedelta(days=1)).isoformat()
        if problem == "wrong_bank":
            data["withdrawalDetails"]["accountNumber"] = "9999999999"
        if problem == "wrong_customer":
            data["customerId"] = "0" * 24
        if problem == "changed_fee":
            data["fee"] = 0
        return data

    api.fact = bad_record
    run(wallet, ident, api)
    with ctx[0]() as db:
        row = db.get(WalletWithdrawal, ident)
        assert row.state == "review" and row.paid_at == paid_at
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 878925
    assert api.calls.count("execute") == 1


def test_verified_reversal_prevents_destructive_downgrade_and_history_rewrite(wallet):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    ctx, _, _ = wallet
    ident, api = submitted_withdrawal(wallet)
    api.status = "success"
    run(wallet, ident, api)
    api.status = "reversed"
    run(wallet, ident, api)
    path = (
        Path(__file__).resolve().parents[1]
        / "api/v1/database/migrations/versions/c02a20261126a_wallet_reversals.py"
    )
    spec = importlib.util.spec_from_file_location("wallet_reversal_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.get(WalletWithdrawal, ident).state = "succeeded"
            db.flush()
        with pytest.raises(DBAPIError), db.begin_nested():
            with Operations.context(MigrationContext.configure(db.connection())):
                migration.downgrade()


def test_wallet_reversal_migration_roundtrip_preserves_a_paid_withdrawal(wallet):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    ctx, cfg, _ = wallet
    ident, api = submitted_withdrawal(wallet)
    api.status = "success"
    run(wallet, ident, api)
    path = (
        Path(__file__).resolve().parents[1]
        / "api/v1/database/migrations/versions/c02a20261126a_wallet_reversals.py"
    )
    spec = importlib.util.spec_from_file_location("wallet_return_roundtrip", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with ctx[0].begin() as db:
        before = service.dto(db.get(WalletWithdrawal, ident))
        with Operations.context(MigrationContext.configure(db.connection())):
            migration.downgrade()
            migration.upgrade()
        assert (
            service.dto(db.get(WalletWithdrawal, ident, populate_existing=True))
            == before
        )
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 878925
    api.status = "reversed"
    run(wallet, ident, api)
    with ctx[0]() as db:
        assert db.get(WalletWithdrawal, ident).state == "reversed"
        assert service.totals(db, ctx[2], cfg)["available_minor"] == 980000
