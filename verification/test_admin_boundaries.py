"""Real cookie/MFA HTTP boundaries and immutable recovery commands, isolated DB."""

import base64
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from api.infrastructure.identity.http import router as identity_router
from api.modules.admin.auth import router as native_auth_router
from api.modules.admin.http import router as admin_router
from api.modules.support.http import router as support_router

app = FastAPI()
app.include_router(identity_router)
app.include_router(support_router)
app.include_router(native_auth_router)
app.include_router(admin_router)
from api.infrastructure.jobs.models import utcnow
from api.modules.admin import auth as native_auth
from api.modules.admin.commands import AdminCommand
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.orchestration_models import FinanceCase
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.support import access
from api.modules.support.models import StaffAssignment, StaffAudit, StaffGrant
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.database import registry  # noqa: F401 - register legacy relationship models
from api.v1.database.db import engine, get_db
from api.v1.utils.config import settings
from verification.admin_factory import native_session

pytestmark = pytest.mark.integration


def test_native_login_preserves_password_and_recovers_expired_cookie(
    operator, monkeypatch
):
    from types import SimpleNamespace

    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.v1.app.cart.managers import cart_manager
    from api.v1.database import db as database
    from api.v1.utils.passwords import pwd_context

    _, factory, uid, _, _, _ = operator
    password = "  Synthetic-admin-password!7  "
    with factory.begin() as db:
        account = db.get(AdminUser, uid)
        account.password_hash = pwd_context.hash(password)
        email = account.email

    calls = []

    async def budget(*args):
        calls.append(args)
        return 60 if len(calls) > 5 else 0

    monkeypatch.setattr(cart_manager, "response", SimpleNamespace(eval=budget))
    monkeypatch.setattr(database, "SessionLocal", factory)
    local = FastAPI()
    local.include_router(native_auth_router)
    local.add_middleware(BrowserBoundary)

    def dependency():
        with factory() as db:
            yield db

    local.dependency_overrides[get_db] = dependency
    with TestClient(local) as client:
        client.cookies.set(native_auth.admin_cookie_name(), "expired-synthetic-cookie")
        token = client.get("/api/v1/admin/auth/csrf").json()["csrf_token"]
        headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": token}
        assert (
            client.post("/api/v1/admin/auth/logout", headers=headers).status_code == 403
        )
        assert (
            client.post(
                "/api/v1/admin/auth/login",
                json={"email": email, "password": password.strip()},
                headers=headers,
            ).status_code
            == 401
        )
        response = client.post(
            "/api/v1/admin/auth/login",
            json={"email": email, "password": password},
            headers=headers,
        )
        assert response.status_code == 200
        assert "httponly" in response.headers["set-cookie"].lower()
        token = response.json()["csrf_token"]
        headers["X-CSRF-Token"] = token
        assert client.get("/api/v1/admin/auth/session").status_code == 200
        assert (
            client.post("/api/v1/admin/auth/logout", headers=headers).status_code == 200
        )
        assert client.get("/api/v1/admin/auth/session").status_code == 401
        headers["X-CSRF-Token"] = client.get("/api/v1/admin/auth/csrf").json()[
            "csrf_token"
        ]
        with factory.begin() as db:
            db.get(AdminUser, uid).password_hash = "malformed-legacy-hash"
        for _ in range(3):
            assert (
                client.post(
                    "/api/v1/admin/auth/login",
                    json={"email": email, "password": password},
                    headers=headers,
                ).status_code
                == 401
            )
        blocked = client.post(
            "/api/v1/admin/auth/login",
            json={"email": email, "password": password},
            headers=headers,
        )
        assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"
        assert calls[-1][-1] == 5


@pytest.fixture
def operator(monkeypatch):
    assert engine.url.database == "backend_verify"
    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"a" * 32).decode()})),
    )
    connection = engine.connect()
    outer = connection.begin()
    factory = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    now = utcnow()
    uid = uuid4()
    seller = uuid4()
    buyer = uuid4()
    store_id = uuid4()
    with factory.begin() as db:
        for ident, name in [(uid, "Operator"), (seller, "Seller"), (buyer, "Buyer")]:
            db.add(
                User(
                    id=ident,
                    first_name="Synthetic",
                    last_name=name,
                    email=f"{ident}@example.test",
                    role=RoleType.BUYER,
                    email_verified=True,
                    is_active=True,
                )
            )
        db.flush()
        db.add(
            Store(
                id=store_id,
                owner_id=seller,
                store_name="Synthetic test store",
                address="Synthetic address",
                location="Akure",
                store_status=StoreStatus.ACTIVE,
            )
        )
        db.flush()
        db.add(
            AdminUser(
                id=uid,
                email="synthetic.operator@example.com",
                first_name="Synthetic",
                last_name="Operator",
                role="Staff",
                password_hash="",
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
        db.flush()
        access.invite(db, uid, sorted(access.PERMISSIONS), "synthetic-operator")
        pair = native_session(db, db.get(AdminUser, uid), settings, now=now)
        db.get(StaffGrant, uid)
        session = db.get(AdminSession, pair.session_id)
        secret = access.begin_enrollment(db, db.get(AdminUser, uid), session, now=now)
        assert access.verify(
            db,
            db.get(AdminUser, uid),
            session,
            access.totp(secret, int(now.timestamp()) // 30),
            now=now,
        )

    def dependency():
        with factory() as db:
            yield db

    old = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = dependency
    client = TestClient(app)
    client.cookies.set(native_auth.admin_cookie_name(), pair.access)
    token = client.get("/api/v1/admin/auth/csrf").json()["csrf_token"]
    headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": token}
    try:
        yield client, factory, uid, store_id, buyer, headers
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old)
        outer.rollback()
        connection.close()


def case(factory, store_id, *, hold=True):
    ident = uuid4()
    with factory.begin() as db:
        db.add(
            FinanceCase(
                id=ident,
                target_kind="payout",
                target_id=uuid4(),
                store_id=store_id,
                provider="synthetic",
                reason="lookup_budget_exhausted",
                state="open",
                financial_hold=hold,
                revision=0,
                created_at=utcnow(),
            )
        )
    return ident


def body(**changes):
    return dict(
        client_id=str(uuid4()),
        expected_revision=0,
        reason="Synthetic operator review reason",
        acknowledged=True,
        **changes,
    )


def test_admin_reads_compile_against_real_schema_and_status_identifies_operator(
    operator,
):
    client, _, uid, _, _, _ = operator
    status = client.get("/api/v1/support/access").json()
    assert (
        status["user_id"] == str(uid) and status["staff_name"] == "Synthetic Operator"
    )
    assert status["mfa_verified"] and status["mfa_expires_at"]
    for path in [
        "analytics/overview",
        "finance/ledger/summary",
        "orders",
        "users",
        "stores",
        "catalog/products",
        "catalog/categories",
        "reviews",
        "disputes",
        "ai/overview",
        "staff",
        "audit",
        "finance/cases",
        "finance/releases",
        "finance/payouts",
    ]:
        response = client.get("/api/v1/admin/" + path)
        assert response.status_code == 200, (path, response.text)
        assert "no-store" in response.headers["cache-control"]
    assert all(
        isinstance(v, str)
        for v in client.get("/api/v1/admin/finance/ledger/summary")
        .json()["accounts"]
        .values()
    )


def test_provider_hold_cannot_be_removed_by_operator_resolution(operator):
    client, factory, _, store_id, _, headers = operator
    ident = case(factory, store_id)
    response = client.post(
        f"/api/v1/admin/finance/cases/{ident}/resolve", json=body(), headers=headers
    )
    assert response.status_code == 409
    with factory() as db:
        row = db.get(FinanceCase, ident)
        assert row.financial_hold and row.state == "open"
        assert not db.scalar(
            select(AdminCommand.id).where(AdminCommand.target_id == ident)
        )


def test_nonfinancial_case_resolution_is_audited_idempotent_and_immutable(operator):
    client, factory, uid, store_id, _, headers = operator
    ident = case(factory, store_id, hold=False)
    command = body()
    url = f"/api/v1/admin/finance/cases/{ident}/resolve"
    first = client.post(url, json=command, headers=headers)
    assert first.status_code == 200, first.text
    assert client.post(url, json=command, headers=headers).json() == first.json()
    assert (
        client.post(
            url,
            json={**command, "reason": "Different operator command reason"},
            headers=headers,
        ).status_code
        == 409
    )
    with factory() as db:
        rows = db.scalars(
            select(AdminCommand).where(AdminCommand.target_id == ident)
        ).all()
        assert len(rows) == 1 and rows[0].reason == command["reason"]
        assert db.scalar(
            select(StaffAudit.id).where(
                StaffAudit.event == "finance_case_resolved", StaffAudit.user_id == uid
            )
        )
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(AdminCommand)
                .where(AdminCommand.id == rows[0].id)
                .values(reason="Rewrite forbidden")
            )


def test_resolution_requires_csrf_fresh_mfa_and_permission(operator):
    client, factory, _uid, store_id, _, headers = operator
    ident = case(factory, store_id, hold=False)
    url = f"/api/v1/admin/finance/cases/{ident}/resolve"
    assert client.post(url, json=body()).status_code == 403
    from api.modules.support.models import StaffElevation

    with factory.begin() as db:
        elevation = db.get(
            StaffElevation,
            native_auth._authenticate(
                db,
                client.cookies.get(native_auth.admin_cookie_name()),
            )[1].id,
        )
        elevation.verified_at -= timedelta(minutes=6)
    assert client.post(url, json=body(), headers=headers).status_code == 403


def order_case(factory, store_id, buyer):
    now = utcnow()
    review_id = uuid4()
    order_id = uuid4()
    cid = uuid4()
    with factory.begin() as db:
        db.add(
            CheckoutReview(
                id=review_id,
                buyer_id=buyer,
                store_id=store_id,
                client_id=uuid4(),
                request={},
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.flush()
        db.add(
            CheckoutOrder(
                id=order_id,
                buyer_id=buyer,
                store_id=store_id,
                review_id=review_id,
                client_id=uuid4(),
                reference="MP-SYN-" + uuid4().hex[:10],
                status="paid",
                snapshot={
                    "known_total_minor": 123456,
                    "fulfilment": {"method": "store_pickup"},
                },
                financial_terms={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.flush()
        db.add(
            DisputeCase(
                id=cid,
                order_id=order_id,
                buyer_id=buyer,
                store_id=store_id,
                reference="DS-SYN-" + uuid4().hex[:10],
                client_id=uuid4(),
                fingerprint="a" * 64,
                reason="incorrect",
                opened_at=now,
                escalation_due_at=now + timedelta(hours=48),
                financial_review_required=False,
            )
        )
    return cid, order_id


def test_case_read_is_assigned_only_and_order_totals_use_snapshot(operator):
    client, factory, uid, store_id, buyer, _ = operator
    cid, oid = order_case(factory, store_id, buyer)
    orders = client.get("/api/v1/admin/orders").json()["items"]
    assert (
        next(row for row in orders if row["id"] == str(oid))["known_total_minor"]
        == "123456"
    )
    with factory.begin() as db:
        db.get(StaffGrant, uid).permissions = ["cases.read"]
    assert client.get("/api/v1/admin/disputes").json()["items"] == []
    with factory.begin() as db:
        db.add(StaffAssignment(user_id=uid, case_id=cid, assigned_at=utcnow()))
    items = client.get("/api/v1/admin/disputes").json()["items"]
    assert len(items) == 1 and items[0]["id"] == str(cid)
    with factory.begin() as db:
        db.get(StaffAssignment, (uid, cid)).revoked_at = utcnow()
    assert client.get("/api/v1/admin/disputes").json()["items"] == []


def test_staff_logout_revokes_server_session(operator):
    client, _, _, _, _, headers = operator
    assert (
        client.post("/api/v1/admin/auth/logout", json={}, headers=headers).status_code
        == 200
    )
    assert client.get("/api/v1/support/access").status_code == 401


def test_restore_requires_command_id_and_preserves_publication_rules(operator):
    from api.modules.catalog.models import CatalogProduct, CatalogUnit, CatalogVariant

    client, factory, _, store_id, _, headers = operator
    pid = uuid4()
    vid = uuid4()
    with factory.begin() as db:
        db.add(
            CatalogProduct(
                id=pid,
                store_id=store_id,
                name="Synthetic product",
                category="Beauty",
                quantity_kind="count",
                base_unit="item",
                price_basis_quantity=1,
                asking_price_minor=10000,
                negotiable=False,
                state="archived",
            )
        )
        db.flush()
        db.add(
            CatalogVariant(
                id=vid,
                product_id=pid,
                sku="SYNTHETIC",
                active=True,
                on_hand_base=1,
                reserved_base=0,
            )
        )
        db.flush()
        db.add(
            CatalogUnit(
                variant_id=vid,
                name="item",
                base_units_per_unit=1,
                minimum_quantity=1,
                increment=1,
                active=True,
            )
        )
    url = f"/api/v1/admin/catalog/products/{pid}/restore"
    assert (
        client.post(
            url,
            json={"reason": "Listing checked and restored", "acknowledged": True},
            headers=headers,
        ).status_code
        == 422
    )
    response = client.post(
        url,
        json={
            "client_id": str(uuid4()),
            "reason": "Listing checked and restored",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    with factory() as db:
        assert db.get(CatalogProduct, pid).state == "published"


def test_later_marketplace_registration_still_excludes_personal_store(operator):
    client, factory, uid, store_id, _, headers = operator
    with factory.begin() as db:
        owner_id = db.get(Store, store_id).owner_id
        db.get(AdminUser, uid).email = db.get(User, owner_id).email
        assert db.get(AdminUser, uid).marketplace_user_id is None
    assert client.get("/api/v1/admin/auth/session").status_code == 200
    with factory() as db:
        assert db.get(AdminUser, uid).marketplace_user_id == owner_id
    assert (
        client.post(
            f"/api/v1/admin/stores/{store_id}/suspend",
            json={"reason": "Personal store must be excluded", "acknowledged": True},
            headers=headers,
        ).status_code
        == 403
    )


def test_native_login_missing_csrf_returns_403_no_store(operator, monkeypatch):
    from types import SimpleNamespace

    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.v1.app.cart.managers import cart_manager
    from api.v1.database import db as database

    _, factory, uid, _, _, _ = operator
    with factory() as db:
        email = db.get(AdminUser, uid).email

    async def allow_rate_limit(*args):
        return 0

    monkeypatch.setattr(cart_manager, "response", SimpleNamespace(eval=allow_rate_limit))
    monkeypatch.setattr(database, "SessionLocal", factory)

    local = FastAPI()
    local.include_router(native_auth_router)
    local.add_middleware(BrowserBoundary)

    def dependency():
        with factory() as db:
            yield db

    local.dependency_overrides[get_db] = dependency
    payload = {"email": email, "password": "Synthetic-password!1"}

    with TestClient(local) as client:
        for req_headers in (
            {},
            {"Origin": settings.CORS_ORIGINS[0]},
            {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": "invalid-token"},
        ):
            response = client.post(
                "/api/v1/admin/auth/login",
                json=payload,
                headers=req_headers,
            )
            assert response.status_code == 403, response.text
            assert response.json()["detail"] == "Invalid request verification"
            assert "no-store" in response.headers.get("cache-control", "").lower()
