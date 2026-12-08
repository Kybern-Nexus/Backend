"""Owned/encrypted merchant bank setup and real cookie/CSRF controls."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from api.infrastructure import payluk_seller_bank as service
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_customers import CustomerIdentity
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_seller_bank_models import (
    PaylukBankDirectory,
    PaylukSellerProfileConsent,
)
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank as Bank
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBankAudit as Audit
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from verification.test_payluk_order_bindings import (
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
def bank_scope(case):
    ctx, _, _, cfg, _ = case
    cfg = cfg.model_copy(
        update={
            "PAYLUK_STAGING_SELLER_BANK_ENABLED": True,
            "PAYLUK_STAGING_ONBOARDING_ENABLED": True,
        }
    )
    factory = sessionmaker(bind=ctx[0].kw["bind"], expire_on_commit=True)
    with factory.begin() as db:
        db.execute(
            delete(PaylukBankDirectory).where(
                PaylukBankDirectory.credential_scope == credential_scope(cfg)
            )
        )
        db.execute(
            delete(PaylukAPIBudget).where(
                PaylukAPIBudget.merchant_id == cfg.PAYLUK_MERCHANT_ID
            )
        )
    try:
        yield ctx, cfg, factory
    finally:
        with factory.begin() as db:
            ids = list(db.scalars(select(Bank.id).where(Bank.user_id == ctx[1])))
            db.execute(delete(Audit).where(Audit.bank_id.in_(ids)))
            db.execute(delete(Bank).where(Bank.user_id == ctx[1]))
            db.execute(
                delete(PaylukSellerProfileConsent).where(
                    PaylukSellerProfileConsent.user_id == ctx[1]
                )
            )
            db.execute(
                delete(PaylukBankDirectory).where(
                    PaylukBankDirectory.credential_scope == credential_scope(cfg)
                )
            )


def reset(scope):
    _, cfg, factory = scope
    with factory.begin() as db:
        row = db.get(PaylukAPIBudget, cfg.PAYLUK_MERCHANT_ID)
        if row:
            row.next_at = utcnow() - timedelta(seconds=1)
            row.lease_until = row.lease_id = None


class API:
    def __init__(self, scope):
        self.scope = scope
        self.calls = []
        self.error = False
        self.changed = False
        self.after = None

    async def close(self):
        pass

    async def banks(self):
        self.calls.append("banks")
        return [{"code": "001", "name": "Synthetic Bank"}]

    async def resolve(self, customer_id, code, number):
        self.calls.append("resolve")
        assert customer_id == "c" * 24
        with self.scope[2]() as db:
            assert db.scalar(
                select(Bank.id).where(
                    Bank.user_id == self.scope[0][1], Bank.state == "resolving"
                )
            )
            assert db.get(PaylukAPIBudget, self.scope[1].PAYLUK_MERCHANT_ID).lease_id
        if self.after:
            self.after()
        if self.error:
            raise TimeoutError()
        return {
            "accountNumber": "9999999999" if self.changed else number,
            "bankCode": code,
            "accountName": "Synthetic Merchant",
        }


def directory(scope, api):
    ctx, cfg, factory = scope
    result = asyncio.run(service.banks(factory, ctx[1], cfg, api=api))
    reset(scope)
    return result


def command(**changes):
    return service.Resolve(
        **(
            {
                "client_id": uuid4(),
                "bank_code": "001",
                "account_number": "0123456789",
                "owner_type": "business",
                "sharing_acknowledged": True,
                "notice_version": service.BANK_NOTICE,
            }
            | changes
        )
    )


def resolve(scope, api, body=None):
    return asyncio.run(
        service.resolve(scope[2], scope[0][1], body or command(), scope[1], api=api)
    )


def test_resolution_requires_confirmation_and_never_asserts_identity(bank_scope):
    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    body = command()
    value = resolve(bank_scope, api, body)
    assert value["state"] == "resolved" and value["account_last_four"] == "6789"
    assert (
        "0123456789" not in str(value)
        and not value["bank_verified"]
        and not value["kyc_approved"]
    )
    with factory.begin() as db:
        row = db.get(Bank, UUID(value["id"]))
        assert "0123456789" not in row.ciphertext
        assert row.notice_version == service.BANK_NOTICE
        before = service.status(db, db.get(User, ctx[1]), cfg)
        assert (
            before["bank"]["state"] == "resolved" and not before["withdrawals_enabled"]
        )
        with pytest.raises(HTTPException):
            service.confirm(db, ctx[1], row.id, False, cfg)
        confirmed = service.confirm(db, ctx[1], row.id, True, cfg)
        assert confirmed["state"] == "confirmed" and confirmed["bank_verified"]
        assert confirmed["kyc_approved"] is False
        service.confirm(db, ctx[1], row.id, True, cfg)
    again = resolve(bank_scope, api, body)
    assert again["state"] == "confirmed" and api.calls == ["banks", "resolve"]
    with factory.begin() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.bank_id == UUID(value["id"]), Audit.kind == "confirmed")
            )
            == 1
        )
        ready = service.status(db, db.get(User, ctx[1]), cfg)
        assert ready["withdrawals_enabled"] and ready["identity_verified"] is False


def test_directory_cache_reuses_verified_provider_list(bank_scope):
    api = API(bank_scope)
    assert directory(bank_scope, api) == directory(bank_scope, api)
    assert api.calls == ["banks"]


def test_changed_nonce_and_unacknowledged_sharing_never_replace_bank_details(
    bank_scope,
):
    api = API(bank_scope)
    directory(bank_scope, api)
    body = command()
    resolve(bank_scope, api, body)
    with pytest.raises(HTTPException):
        resolve(
            bank_scope, api, body.model_copy(update={"account_number": "9999999999"})
        )
    with pytest.raises(HTTPException):
        resolve(bank_scope, api, command(sharing_acknowledged=False))
    assert api.calls == ["banks", "resolve"]


def test_read_only_provider_timeout_can_retry_same_command_without_new_record(
    bank_scope,
):
    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    body = command()
    api.error = True
    with pytest.raises(HTTPException):
        resolve(bank_scope, api, body)
    api.error = False
    reset(bank_scope)
    assert resolve(bank_scope, api, body)["state"] == "resolved"
    with factory() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(Bank).where(Bank.user_id == ctx[1])
            )
            == 1
        )


@pytest.mark.parametrize("change", ["number", "profile"])
def test_mismatched_response_or_changed_profile_requires_review(bank_scope, change):
    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    if change == "number":
        api.changed = True
    else:

        def changed():
            with factory.begin() as db:
                db.get(User, ctx[1]).phone = "08000000009"

        api.after = changed
    value = resolve(bank_scope, api)
    assert value["state"] == "review"
    with factory.begin() as db:
        with pytest.raises(HTTPException):
            service.confirm(db, ctx[1], UUID(value["id"]), True, cfg)


def test_new_bank_check_prevents_confirmation_of_old_bank(bank_scope):
    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    old = resolve(bank_scope, api)
    reset(bank_scope)
    fresh = resolve(bank_scope, api, command(account_number="0123456780"))
    with factory.begin() as db:
        with pytest.raises(HTTPException):
            service.confirm(db, ctx[1], UUID(old["id"]), True, cfg)
        assert (
            service.confirm(db, ctx[1], UUID(fresh["id"]), True, cfg)["state"]
            == "confirmed"
        )


def test_buyer_cannot_use_merchant_bank_setup(bank_scope):
    ctx, cfg, factory = bank_scope
    with factory.begin() as db:
        with pytest.raises(HTTPException):
            service.status(db, db.get(User, ctx[2]), cfg)


def test_another_merchant_cannot_read_or_confirm_bank_details(bank_scope):
    from api.infrastructure.payluk_persistence import profile_digest, user_profile
    from api.v1.app.enums.enums import RoleType
    from api.v1.app.store.models.store_model import Store

    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    value = resolve(bank_scope, api)
    actor, store_id, binding_id = uuid4(), uuid4(), uuid4()
    with factory.begin() as db:
        user = User(
            id=actor,
            role=RoleType.MERCHANT,
            first_name="Synthetic",
            last_name="Other",
            email=f"{actor}@example.test",
            phone="08000000003",
            email_verified=True,
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(
            Store(
                id=store_id,
                owner_id=actor,
                store_name="Synthetic other shop",
                location="Lagos",
                address="Synthetic",
            )
        )
        db.add(
            PaylukCustomerBinding(
                id=binding_id,
                environment="test",
                merchant_id=cfg.PAYLUK_MERCHANT_ID,
                user_id=actor,
                profile_digest=profile_digest(user_profile(user), actor, cfg),
                encrypted_profile="synthetic-profile",
                consent_version="test",
                consent_at=utcnow(),
                customer_id="d" * 24,
                state="verified",
                verified_at=utcnow(),
            )
        )
    try:
        with factory.begin() as db:
            assert service.status(db, db.get(User, actor), cfg)["bank"] is None
            with pytest.raises(HTTPException) as exc:
                service.confirm(db, actor, UUID(value["id"]), True, cfg)
            assert exc.value.status_code == 404
    finally:
        with factory.begin() as db:
            db.execute(
                delete(PaylukCustomerBinding).where(
                    PaylukCustomerBinding.id == binding_id
                )
            )
            db.execute(delete(Store).where(Store.id == store_id))
            db.execute(delete(User).where(User.id == actor))


def test_resolved_bank_and_audit_are_immutable(bank_scope):
    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    value = resolve(bank_scope, api)
    with factory.begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.get(Bank, UUID(value["id"])).ciphertext = "changed"
            db.flush()
        with pytest.raises(DBAPIError), db.begin_nested():
            row = db.scalar(select(Audit).where(Audit.bank_id == UUID(value["id"])))
            row.kind = "confirmed"
            db.flush()


def test_profile_consent_is_stored_but_never_kyc_approval(bank_scope):
    ctx, cfg, factory = bank_scope
    client = uuid4()

    class Customers:
        def verify(self, identity, profile):
            return CustomerIdentity("c" * 24, True, True, True)

    with pytest.raises(HTTPException):
        service.enroll(
            factory, ctx[1], False, cfg, client_id=client, adapter=Customers()
        )
    assert service.enroll(
        factory, ctx[1], True, cfg, client_id=client, adapter=Customers()
    ) == {"state": "verified"}
    reset(bank_scope)
    service.enroll(factory, ctx[1], True, cfg, client_id=client, adapter=Customers())
    with factory.begin() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaylukSellerProfileConsent)
                .where(PaylukSellerProfileConsent.user_id == ctx[1])
            )
            == 1
        )
        assert not service.status(db, db.get(User, ctx[1]), cfg)["withdrawals_enabled"]


def test_missing_social_login_phone_is_added_only_with_profile_consent(bank_scope):
    ctx, cfg, factory = bank_scope
    client = uuid4()

    class Customers:
        def verify(self, identity, profile):
            return CustomerIdentity("c" * 24, True, True, True)

    with factory.begin() as db:
        db.get(User, ctx[1]).phone = None
    assert service.enroll(
        factory, ctx[1], True, cfg, client_id=client, adapter=Customers()
    ) == {"state": "profile_required"}
    assert service.enroll(
        factory,
        ctx[1],
        True,
        cfg,
        client_id=client,
        phone="+2348000000002",
        adapter=Customers(),
    ) == {"state": "verified"}
    with factory.begin() as db:
        user = db.get(User, ctx[1])
        assert user.phone == "08000000002"
        assert not service.status(db, user, cfg)["withdrawals_enabled"]


@pytest.fixture
def browser(bank_scope, monkeypatch):
    from redis.asyncio import Redis

    from api.infrastructure import payluk_seller_bank_http as http
    from api.infrastructure.identity import http as auth
    from api.infrastructure.identity import sessions
    from api.modules.commerce import ledger_http
    from api.v1.app.cart.managers import cart_manager

    ctx, cfg, factory = bank_scope
    rate_redis = Redis.from_url(cfg.REDIS_URL.get_secret_value(), decode_responses=True)
    monkeypatch.setattr(cart_manager, "response", rate_redis)
    api = API(bank_scope)
    monkeypatch.setattr(http, "settings", cfg)
    monkeypatch.setattr(http, "SessionLocal", factory)
    import api.v1.utils.config as configuration

    monkeypatch.setattr(configuration, "settings", cfg)
    monkeypatch.setattr(service, "BankAPI", lambda config: api)
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(http.router)
    app.include_router(ledger_http.router)

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[http.limit] = lambda: None
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, ctx[1]), cfg)
    with TestClient(app, headers={"Origin": cfg.CORS_ORIGINS[0]}) as client:
        client.cookies.set(sessions.cookie_names(cfg)["access"], pair.access)
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        try:
            yield client, {"X-CSRF-Token": token}, api
        finally:
            client.portal.call(rate_redis.aclose)


def test_actual_cookie_routes_enforce_csrf_and_recent_auth(bank_scope, browser):
    from api.infrastructure.identity.models import BrowserSession

    ctx, cfg, factory = bank_scope
    client, headers, api = browser
    root = "/api/v1/commerce/payouts/setup"
    assert client.get(root + "/banks").status_code == 200
    reset(bank_scope)
    body = command().model_dump(mode="json")
    assert client.post(root + "/resolve", json=body).status_code == 403
    response = client.post(root + "/resolve", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store, private"
    value = response.json()
    assert "0123456789" not in response.text
    with factory.begin() as db:
        row = db.scalar(select(BrowserSession).where(BrowserSession.user_id == ctx[1]))
        row.authenticated_at = utcnow() - timedelta(minutes=16)
    assert (
        client.post(
            root + "/" + value["id"] + "/confirm",
            json={"acknowledged": True},
            headers=headers,
        ).status_code
        == 403
    )


def test_actual_routes_enable_bank_policy_but_still_require_a_fee_quote(
    bank_scope, browser
):
    ctx, cfg, factory = bank_scope
    client, headers, api = browser
    root = "/api/v1/commerce/payouts/setup"
    client.get(root + "/banks")
    reset(bank_scope)
    value = client.post(
        root + "/resolve", json=command().model_dump(mode="json"), headers=headers
    ).json()
    assert (
        client.post(
            root + "/" + value["id"] + "/confirm",
            json={"acknowledged": True},
            headers=headers,
        ).status_code
        == 200
    )
    status = client.get("/api/v1/commerce/payouts/eligibility").json()
    assert (
        status["bank"]["state"] == "confirmed"
        and status["withdrawals_enabled"]
        and status["verification_available"]
        and not status["identity_verified"]
        and not status["bank"]["kyc_approved"]
    )
    assert (
        client.post(
            "/api/v1/commerce/payouts",
            json={"client_id": str(uuid4()), "amount_minor": 100000},
            headers=headers,
        ).status_code
        == 422
    )


def test_confirmed_bank_reports_financial_review_without_another_verification_requirement(
    bank_scope,
):
    from api.modules.commerce.orchestration_models import FinanceCase

    ctx, cfg, factory = bank_scope
    api = API(bank_scope)
    directory(bank_scope, api)
    value = resolve(bank_scope, api)
    with factory.begin() as db:
        service.confirm(db, ctx[1], UUID(value["id"]), True, cfg)
        user = db.get(User, ctx[1])
        store = service.merchant_store(db, user)
        db.add(
            FinanceCase(
                id=uuid4(),
                target_kind="release",
                target_id=uuid4(),
                store_id=store.id,
                provider="payluk",
                reason="release_booking_blocked",
                state="open",
                financial_hold=True,
                revision=0,
                created_at=utcnow(),
            )
        )
        db.flush()
        status = service.status(db, user, cfg)
        assert status["status"] == "review_required"
        assert status["review_kind"] == "financial_reconciliation"
        assert status["bank_configured"] and status["bank"]["bank_verified"]
        assert not status["withdrawals_enabled"]
        assert (
            not status["identity_verification_required"]
            and not status["business_verification_required"]
        )
        assert "support" in status["message"]
