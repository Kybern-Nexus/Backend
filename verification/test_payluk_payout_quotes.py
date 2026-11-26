"""Real PostgreSQL fee consent and reservations; provider I/O stays synthetic."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from api.infrastructure import payluk_payout_quotes as quotes
from api.infrastructure import payluk_seller_bank as banks
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    major_units,
)
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_payout import PaylukPayoutAdapter
from api.infrastructure.payluk_payout_quote_models import PaylukPayoutQuote as Quote
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank as Bank
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce import ledger, payouts
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.payout_models import PayoutRequest
from api.v1.app.user.models.user_model import User
from verification.test_marketplace_cart import body
from verification.test_marketplace_cart import buyer_cart as base_buyer_cart
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import (
    capture,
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
def buyer_cart(base_buyer_cart):
    ctx, guest = base_buyer_cart
    with ctx[0].begin() as db:
        db.get(CatalogProduct, body(ctx).product_id).asking_price_minor = 1000000
    return ctx, guest


@pytest.fixture
def quote_scope(capture):
    ctx, attempt_id, _, _, ids = capture
    cfg, at = verified(capture)
    cfg = cfg.model_copy(update={"PAYLUK_STAGING_SELLER_BANK_ENABLED": True})
    factory = ctx[0]
    bank_id = uuid4()
    details = {
        "bankCode": "058",
        "bankName": "Synthetic Bank",
        "accountNumber": "0123456789",
        "accountName": "Synthetic Seller",
    }
    with factory.begin() as db:
        apply_capture(db, ctx[2], attempt_id, config=cfg, now=at)
        item = db.scalar(select(LedgerItem).where(LedgerItem.attempt_id == attempt_id))
        ledger.transfer(
            db,
            ctx[3],
            item.id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id="synthetic-receipt",
                authority_kind="receipt_confirmed",
                source="seller_held",
                target="seller_available",
                amount_minor=item.seller_net_minor,
            ),
            now=at,
        )
        binding = db.get(PaylukCustomerBinding, ids[1])
        bank = Bank(
            id=bank_id,
            store_id=ctx[3],
            user_id=ctx[1],
            binding_id=binding.id,
            merchant_id=42,
            credential_scope=credential_scope(cfg),
            profile_digest=binding.profile_digest,
            client_id=uuid4(),
            fingerprint="1" * 64,
            owner_type="individual",
            notice_version="synthetic",
            ciphertext="",
            state="confirmed",
            created_at=utcnow(),
            confirmed_at=utcnow(),
            expires_at=utcnow() + timedelta(hours=1),
        )
        bank.ciphertext = seal(canonical(details).encode(), banks.aad(bank), cfg)
        db.add(bank)
        budget = db.get(PaylukAPIBudget, 42)
        budget.next_at = utcnow() - timedelta(seconds=1)
        budget.lease_id = budget.lease_until = None
    api = API(details)
    scope = SimpleNamespace(ctx=ctx, cfg=cfg, factory=factory, api=api, bank_id=bank_id)
    try:
        yield scope
    finally:
        with factory.begin() as db:
            db.execute(delete(Quote).where(Quote.store_id == ctx[3]))
            db.execute(delete(Bank).where(Bank.store_id == ctx[3]))


class API:
    def __init__(self, bank):
        self.bank, self.creates, self.reads, self.records, self.error = (
            bank,
            0,
            0,
            {},
            False,
        )
        self.verifies = 0

    async def create_withdrawal(self, **kwargs):
        self.creates += 1
        data = {
            "id": uuid4().hex[:24],
            "reference": kwargs["reference"],
            "amount": major_units(kwargs["amount_minor"]),
            "fee": "10.75",
            "currency": "NGN",
            "creditType": "debit",
            "transactionType": "withdrawal",
            "status": "pending",
            "withdrawalDetails": self.bank,
            "customerId": "c" * 24,
            "createdAt": utcnow().isoformat(),
        }
        self.records[kwargs["reference"]] = data
        if self.error:
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def transaction(self, reference, **kwargs):
        self.reads += 1
        return CanonicalRecord(self.records[reference])

    async def verify_payment(self, reference, **kwargs):
        self.verifies += 1
        self.records[reference].update(status="success", updatedAt=utcnow().isoformat())
        return CanonicalRecord({"message": "Accepted"})


def prepare_quote(scope, amount=100000, client=None):
    with scope.factory() as db:
        return asyncio.run(
            quotes.prepare(
                db,
                db.get(User, scope.ctx[1]),
                client or uuid4(),
                amount,
                scope.cfg,
                api=scope.api,
                session_factory=scope.factory,
            )
        )


def reset_budget(scope):
    with scope.factory.begin() as db:
        row = db.get(PaylukAPIBudget, 42)
        row.next_at = utcnow() - timedelta(seconds=1)


def test_fee_is_quoted_before_reservation_and_confirmed_once(quote_scope):
    s = quote_scope
    quoted = prepare_quote(s)
    assert quoted["fee_minor"] == "1075" and quoted["amount_minor"] == "101075"
    assert quoted["confirmation_required"] and s.api.creates == 1
    with s.factory() as db:
        assert (
            db.scalar(
                select(PayoutRequest.id).where(PayoutRequest.store_id == s.ctx[3])
            )
            is None
        )
        row = db.get(Quote, UUID(quoted["id"]))
        assert "0123456789" not in row.encrypted_record
        reference = row.reference
    client = uuid4()
    for _ in range(2):
        with s.factory.begin() as db:
            result = quotes.confirm(
                db,
                db.get(User, s.ctx[1]),
                UUID(quoted["id"]),
                quoted["quote_version"],
                client,
                True,
                s.cfg,
            )
            assert result["amount_minor"] == 101075 and result["fee_minor"] == 1075
            assert (
                result["bank_net_minor"] == 100000 and result["reference"] == reference
            )
    assert s.api.creates == 1


@pytest.mark.parametrize("problem", ["consent", "version", "expired", "changed_bank"])
def test_unaccepted_or_stale_quote_never_reserves(quote_scope, problem, monkeypatch):
    s = quote_scope
    quoted = prepare_quote(s)
    if problem == "expired":
        future = utcnow() + timedelta(minutes=11)
        monkeypatch.setattr(quotes, "utcnow", lambda: future)
    if problem == "changed_bank":
        with s.factory.begin() as db:
            old = db.get(Bank, s.bank_id)
            values = {
                column.name: getattr(old, column.name)
                for column in Bank.__table__.columns
            }
            values.update(id=uuid4(), client_id=uuid4(), created_at=utcnow())
            replacement = Bank(**values)
            replacement.ciphertext = seal(
                canonical(banks.details(old, s.cfg)).encode(),
                banks.aad(replacement),
                s.cfg,
            )
            db.add(replacement)
    with s.factory.begin() as db:
        with pytest.raises(HTTPException):
            quotes.confirm(
                db,
                db.get(User, s.ctx[1]),
                UUID(quoted["id"]),
                "f" * 64 if problem == "version" else quoted["quote_version"],
                uuid4(),
                problem != "consent",
                s.cfg,
            )
        assert (
            db.scalar(
                select(PayoutRequest.id).where(PayoutRequest.store_id == s.ctx[3])
            )
            is None
        )


def test_full_balance_cannot_hide_the_added_fee(quote_scope):
    s = quote_scope
    with s.factory() as db:
        available = int(
            ledger.merchant_summary(db, db.get(User, s.ctx[1]))["available_minor"]
        )
    quoted = prepare_quote(s, available)
    assert quoted["fee_minor"] == "1075" and not quoted["confirmation_required"]
    with s.factory.begin() as db, pytest.raises(HTTPException):
        quotes.confirm(
            db,
            db.get(User, s.ctx[1]),
            UUID(quoted["id"]),
            quoted["quote_version"],
            uuid4(),
            True,
            s.cfg,
        )


def test_response_loss_recovers_existing_intent_without_recreation(quote_scope):
    s = quote_scope
    s.api.error = True
    client = uuid4()
    first = prepare_quote(s, client=client)
    assert first["state"] == "unknown" and first["fee_minor"] is None
    reset_budget(s)
    second = prepare_quote(s, client=client)
    assert second["state"] == "quoted" and second["fee_minor"] == "1075"
    assert s.api.creates == 1 and s.api.reads == 1


def test_other_user_cannot_read_quote(quote_scope):
    s = quote_scope
    quoted = prepare_quote(s)
    with s.factory() as db, pytest.raises(HTTPException):
        quotes.owned(db, db.get(User, s.ctx[2]), UUID(quoted["id"]))


@pytest.mark.parametrize("changed_fee", [False, True])
def test_execution_reuses_intent_and_checks_the_consented_fee(quote_scope, changed_fee):
    from api.modules.commerce.payout_adapters import execute

    s = quote_scope
    quoted = prepare_quote(s)
    with s.factory.begin() as db:
        result = quotes.confirm(
            db,
            db.get(User, s.ctx[1]),
            UUID(quoted["id"]),
            quoted["quote_version"],
            uuid4(),
            True,
            s.cfg,
        )
        before = int(
            ledger.merchant_summary(db, db.get(User, s.ctx[1]))["available_minor"]
        )
    if changed_fee:
        s.api.records[result["reference"]]["fee"] = "100"
    adapter = PaylukPayoutAdapter(s.cfg, adapter=s.api, session_factory=s.factory)
    actual = asyncio.run(execute(s.factory, UUID(result["id"]), adapter))
    assert s.api.creates == 1
    if changed_fee:
        assert actual["state"] == "unknown" and s.api.verifies == 0
    else:
        assert actual["state"] == "succeeded" and s.api.verifies == 1
        with s.factory() as db:
            assert (
                int(
                    ledger.merchant_summary(db, db.get(User, s.ctx[1]))[
                        "available_minor"
                    ]
                )
                == before
            )


def test_quoted_fee_and_binding_are_immutable(quote_scope):
    from sqlalchemy.exc import DBAPIError

    s = quote_scope
    quoted = prepare_quote(s)
    for field, value in [("fee_minor", 0), ("amount_minor", 200000)]:
        with s.factory.begin() as db, pytest.raises(DBAPIError), db.begin_nested():
            setattr(db.get(Quote, UUID(quoted["id"])), field, value)
            db.flush()


def test_cookie_csrf_and_exact_fee_confirmation_http(quote_scope, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from redis.asyncio import Redis

    from api.infrastructure.identity import sessions
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity.http import router as auth_router
    from api.modules.commerce.ledger_http import router
    from api.v1.app.cart.managers import cart_manager
    from api.v1.database.db import get_db
    from api.v1.utils import config

    s = quote_scope
    rate_redis = Redis.from_url(
        s.cfg.REDIS_URL.get_secret_value(), decode_responses=True
    )
    monkeypatch.setattr(cart_manager, "response", rate_redis)
    monkeypatch.setattr(config, "settings", s.cfg)
    original = quotes.prepare

    async def prepare(*args, **kwargs):
        return await original(*args, **kwargs, api=s.api, session_factory=s.factory)

    monkeypatch.setattr(quotes, "prepare", prepare)
    app = FastAPI()
    app.add_middleware(BrowserBoundary)
    app.include_router(auth_router)
    app.include_router(router)

    def db_session():
        with s.factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_session
    with s.factory.begin() as db:
        pair = sessions.create(db, db.get(User, s.ctx[1]), s.cfg)
    with TestClient(app, headers={"Origin": s.cfg.CORS_ORIGINS[0]}) as client:
        command = {"client_id": str(uuid4()), "amount_minor": 100000}
        assert (
            client.post("/api/v1/commerce/payouts/quotes", json=command).status_code
            == 401
        )
        client.cookies.set(sessions.cookie_names(s.cfg)["access"], pair.access)
        assert (
            client.post("/api/v1/commerce/payouts/quotes", json=command).status_code
            == 403
        )
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf
        forged = client.post(
            "/api/v1/commerce/payouts/quotes", json=command | {"fee_minor": 0}
        )
        assert forged.status_code == 422 and s.api.creates == 0
        response = client.post("/api/v1/commerce/payouts/quotes", json=command)
        assert response.status_code == 200, response.text
        assert "no-store" in response.headers["cache-control"]
        quote = response.json()
        confirm = {
            "client_id": str(uuid4()),
            "quote_id": quote["id"],
            "quote_version": quote["quote_version"],
            "acknowledged": False,
        }
        assert client.post("/api/v1/commerce/payouts", json=confirm).status_code == 409
        done = client.post(
            "/api/v1/commerce/payouts", json=confirm | {"acknowledged": True}
        )
        assert done.status_code == 200, done.text
        assert (
            done.json()["amount_minor"] == 101075
            and done.json()["bank_net_minor"] == 100000
        )
        assert s.api.creates == 1 and s.api.verifies == 0
        client.portal.call(rate_redis.aclose)


def test_populated_quote_migration_refuses_downgrade(quote_scope):
    import importlib

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    s = quote_scope
    quoted = prepare_quote(s)
    migration = importlib.import_module(
        "api.v1.database.migrations.versions.t03h20261124a_payout_fee_quotes"
    )
    with s.factory.begin() as db:
        with (
            pytest.raises(DBAPIError),
            db.begin_nested(),
            Operations.context(MigrationContext.configure(db.connection())),
        ):
            migration.downgrade()
        assert db.get(Quote, UUID(quoted["id"])).state == "quoted"


def test_parallel_confirmation_reserves_only_once(quote_scope):
    from concurrent.futures import ThreadPoolExecutor

    s = quote_scope
    quoted = prepare_quote(s)
    client = uuid4()

    def confirm():
        with s.factory.begin() as db:
            return quotes.confirm(
                db,
                db.get(User, s.ctx[1]),
                UUID(quoted["id"]),
                quoted["quote_version"],
                client,
                True,
                s.cfg,
            )["id"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: confirm(), range(2)))
    assert results[0] == results[1]
    with s.factory() as db:
        payouts_created = list(
            db.scalars(select(PayoutRequest).where(PayoutRequest.store_id == s.ctx[3]))
        )
        assert len(payouts_created) == 1 and payouts_created[0].amount_minor == 101075


@pytest.mark.parametrize("terminal", ["failed", "reversed"])
def test_canonical_payout_return_restores_principal_and_fee_once(quote_scope, terminal):
    from api.modules.commerce.payout_adapters import execute
    from api.modules.commerce.ledger_models import LedgerJournal
    from sqlalchemy import func

    s = quote_scope
    with s.factory() as db:
        initial = int(
            ledger.merchant_summary(db, db.get(User, s.ctx[1]))["available_minor"]
        )
    quoted = prepare_quote(s)
    with s.factory.begin() as db:
        result = quotes.confirm(
            db,
            db.get(User, s.ctx[1]),
            UUID(quoted["id"]),
            quoted["quote_version"],
            uuid4(),
            True,
            s.cfg,
        )
    if terminal == "failed":

        async def fail(reference, **kwargs):
            s.api.verifies += 1
            s.api.records[reference].update(
                status="failed", updatedAt=utcnow().isoformat()
            )
            return CanonicalRecord({"message": "Rejected"})

        s.api.verify_payment = fail
    adapter = PaylukPayoutAdapter(s.cfg, adapter=s.api, session_factory=s.factory)
    first = asyncio.run(execute(s.factory, UUID(result["id"]), adapter))
    if terminal == "reversed":
        assert first["state"] == "succeeded"
        s.api.records[result["reference"]].update(
            status="reversed", updatedAt=utcnow().isoformat()
        )
        first = asyncio.run(
            execute(s.factory, UUID(result["id"]), adapter, lookup_only=True)
        )
    assert first["state"] == terminal
    assert first["returned_minor"] == 101075 and not first["reconciliation_required"]
    with s.factory() as db:
        assert (
            int(ledger.merchant_summary(db, db.get(User, s.ctx[1]))["available_minor"])
            == initial
        )
        journals = db.scalar(select(func.count()).select_from(LedgerJournal))
    repeated = asyncio.run(
        execute(s.factory, UUID(result["id"]), adapter, lookup_only=True)
    )
    assert repeated["state"] == terminal
    with s.factory() as db:
        assert db.scalar(select(func.count()).select_from(LedgerJournal)) == journals
        assert (
            int(ledger.merchant_summary(db, db.get(User, s.ctx[1]))["available_minor"])
            == initial
        )
    assert s.api.creates == 1 and s.api.verifies == 1
