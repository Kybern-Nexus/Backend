"""Verification tests for Part 1 app self-service fixes, waitlist sync, StaffWork hooks, and health probes."""

from datetime import timedelta
import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from api.infrastructure.identity import sessions
from api.infrastructure.identity.http import router as identity_router
from api.infrastructure.identity.models import BrowserSession
from api.modules.mobile_auth.models import MobileSession
from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import benefits_http
from api.modules.commerce.benefit_models import WaitlistEntry
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.reservation_models import StockReservation
from api.modules.commerce import reservations
from api.modules.support.models import StaffWork
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.user.resources import user_resources
from api.v1.database import registry  # noqa: F401
from api.v1.database.db import engine, get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

pytestmark = pytest.mark.integration


class _FakeAsyncRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None):
        self.store[key] = value
        return True

    async def get(self, key: str):
        return self.store.get(key)

    async def delete(self, key: str):
        self.store.pop(key, None)
        return 1

    async def ping(self):
        return True


@pytest.fixture
def isolated_db():
    assert engine.url.database == "backend_verify"
    connection = engine.connect()
    outer = connection.begin()
    factory = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield factory
    finally:
        outer.rollback()
        connection.close()


def _browser_client(factory, user_id):
    app = FastAPI()
    app.include_router(identity_router)
    app.include_router(user_resources.router)
    app.include_router(benefits_http.router)

    def dep():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = dep
    now = utcnow()
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, user_id), settings, now=now)
    client = TestClient(app)
    names = sessions.cookie_names(settings)
    client.cookies.set(names["access"], pair.access)
    client.cookies.set(names["refresh"], pair.refresh)
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": token}
    return client, headers


def test_waitlist_webhook_sync_hmac_and_rejection(isolated_db, monkeypatch):
    app = FastAPI()
    app.include_router(benefits_http.router)

    def dep():
        with isolated_db() as db:
            yield db

    app.dependency_overrides[get_db] = dep
    secret = "test-waitlist-hmac-secret-32chars"
    monkeypatch.setattr(settings, "WAITLIST_WEBHOOK_SECRET", SecretStr(secret))

    payload = {
        "id": str(uuid4()),
        "email": f"waitlist.{uuid4().hex[:8]}@example.com",
        "role": "seller",
        "createdAt": (utcnow() - timedelta(minutes=5)).isoformat(),
    }
    raw = json.dumps(payload).encode()
    valid_sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()

    with TestClient(app) as client:
        bad = client.post(
            "/api/v1/commerce/merchant-benefits/waitlist-sync",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Waitlist-Signature": "deadbeef",
            },
        )
        assert bad.status_code == 403

        ok = client.post(
            "/api/v1/commerce/merchant-benefits/waitlist-sync",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Waitlist-Signature": valid_sig,
            },
        )
        assert ok.status_code == 200
        assert ok.json()["synced"] is True

    with isolated_db() as db:
        from api.modules.commerce.benefits import email_digest

        entry = db.get(WaitlistEntry, email_digest(payload["email"]))
        assert entry is not None
        assert entry.source_ref == f"martsplaza-waitlist:{payload['id']}"


def test_staff_work_auto_created_on_finance_case(isolated_db):
    from api.modules.commerce import finance_cases
    from api.modules.commerce.payment_models import PaymentAttempt

    now = utcnow()
    seller_id = uuid4()
    buyer_id = uuid4()
    store_id = uuid4()
    order_id = uuid4()
    review_id = uuid4()
    attempt_id = uuid4()
    with isolated_db.begin() as db:
        for uid, tag in ((seller_id, "s"), (buyer_id, "b")):
            db.add(
                User(
                    id=uid,
                    first_name="Test",
                    last_name=tag,
                    email=f"{tag}-{uid}@example.test",
                    role=RoleType.MERCHANT if tag == "s" else RoleType.BUYER,
                    email_verified=True,
                    is_active=True,
                )
            )
        db.flush()
        db.add(
            Store(
                id=store_id,
                owner_id=seller_id,
                store_name="AutoWork Store",
                address="Akure",
                location="Akure",
                store_status=StoreStatus.ACTIVE,
            )
        )
        db.flush()
        db.add(
            CheckoutReview(
                id=review_id,
                buyer_id=buyer_id,
                store_id=store_id,
                client_id=uuid4(),
                request={},
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.add(
            CheckoutOrder(
                id=order_id,
                reference=f"MP-TEST-{uuid4().hex[:8]}",
                buyer_id=buyer_id,
                store_id=store_id,
                review_id=review_id,
                client_id=uuid4(),
                fingerprint=uuid4().hex,
                status="paid",
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.add(
            PaymentAttempt(
                id=attempt_id,
                order_id=order_id,
                client_id=uuid4(),
                provider="payluk",
                reference=f"PAY-{uuid4().hex[:8]}",
                quote={},
                fingerprint=uuid4().hex,
                state="review",
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.flush()
        case = finance_cases.open_case(
            db, "settlement", attempt_id, "manual_review", financial_hold=True, now=now
        )
        work = db.scalar(select(StaffWork).where(StaffWork.finance_id == case.id))
        assert work is not None
        assert work.reference.startswith("SW-")


def test_revoke_all_sessions_clears_browser_and_mobile_sessions(isolated_db):
    uid = uuid4()
    now = utcnow()
    with isolated_db.begin() as db:
        db.add(
            User(
                id=uid,
                first_name="Revoke",
                last_name="Tester",
                email=f"revoke-{uid}@example.test",
                role=RoleType.BUYER,
                email_verified=True,
                is_active=True,
            )
        )
        db.flush()
        db.add(
            MobileSession(
                id=uuid4(),
                user_id=uid,
                device_id="test-device",
                platform="android",
                created_at=now,
                authenticated_at=now,
                expires_at=now + timedelta(days=7),
                idle_expires_at=now + timedelta(days=7),
                version=1,
            )
        )

    client, headers = _browser_client(isolated_db, uid)
    try:
        res = client.post("/api/v1/auth/sessions/revoke-all", json={}, headers=headers)
        assert res.status_code == 200
    finally:
        client.close()

    with isolated_db() as db:
        active_browser = db.scalars(
            select(BrowserSession).where(
                BrowserSession.user_id == uid, BrowserSession.revoked_at.is_(None)
            )
        ).all()
        active_mobile = db.scalars(
            select(MobileSession).where(
                MobileSession.user_id == uid, MobileSession.revoked_at.is_(None)
            )
        ).all()
        assert active_browser == []
        assert active_mobile == []


def test_phone_otp_request_verify_uniqueness_and_lockout(isolated_db, monkeypatch):
    from fastapi_limiter import FastAPILimiter

    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(FastAPILimiter, "redis", fake_redis)
    sent: list[dict] = []

    async def fake_send_email(to_email, subject, body, **kwargs):
        sent.append({"to": to_email, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(user_resources, "send_email", fake_send_email)

    u1, u2 = uuid4(), uuid4()
    with isolated_db.begin() as db:
        db.add(
            User(
                id=u1,
                first_name="Phone",
                last_name="One",
                email=f"p1-{u1}@example.test",
                role=RoleType.BUYER,
                email_verified=True,
                is_active=True,
            )
        )
        db.add(
            User(
                id=u2,
                first_name="Phone",
                last_name="Two",
                email=f"p2-{u2}@example.test",
                phone="+2348099998888",
                role=RoleType.BUYER,
                email_verified=True,
                is_active=True,
            )
        )

    client, headers = _browser_client(isolated_db, u1)
    try:
        # Cross-account duplicate rejected
        dup = client.post(
            "/api/v1/user/phone/request-otp",
            json={"phone": "08099998888"},
            headers=headers,
        )
        assert dup.status_code == 409

        # Valid request sends 6-digit code
        req = client.post(
            "/api/v1/user/phone/request-otp",
            json={"phone": "08031234567"},
            headers=headers,
        )
        assert req.status_code == 200
        assert len(sent) == 1
        import re

        match = re.search(r"\b(\d{6})\b", sent[0]["body"])
        assert match is not None
        code = match.group(1)

        # Wrong code increments attempts
        wrong_code = "000000" if code != "000000" else "999999"
        for _ in range(5):
            bad = client.post(
                "/api/v1/user/phone/verify-otp",
                json={"phone": "08031234567", "code": wrong_code},
                headers=headers,
            )
            assert bad.status_code == 400
        locked = client.post(
            "/api/v1/user/phone/verify-otp",
            json={"phone": "08031234567", "code": code},
            headers=headers,
        )
        assert locked.status_code == 429

        # Fresh OTP succeeds and updates user phone
        req2 = client.post(
            "/api/v1/user/phone/request-otp",
            json={"phone": "08031234567"},
            headers=headers,
        )
        assert req2.status_code == 200
        code2 = re.search(r"\b(\d{6})\b", sent[-1]["body"]).group(1)
        ok = client.post(
            "/api/v1/user/phone/verify-otp",
            json={"phone": "08031234567", "code": code2},
            headers=headers,
        )
        assert ok.status_code == 200
    finally:
        client.close()

    with isolated_db() as db:
        assert db.get(User, u1).phone == "+2348031234567"


def test_automated_clean_account_deletion_and_obligation_block(isolated_db):
    uid = uuid4()
    seller_id = uuid4()
    store_id = uuid4()
    review_id = uuid4()
    order_id = uuid4()
    now = utcnow()
    password = "Strong-Delete-Pass!9"

    with isolated_db.begin() as db:
        db.add(
            User(
                id=uid,
                first_name="Delete",
                last_name="Buyer",
                email=f"del-{uid}@example.test",
                hashed_password=pwd_context.hash(password),
                role=RoleType.BUYER,
                email_verified=True,
                is_active=True,
            )
        )
        db.add(
            User(
                id=seller_id,
                first_name="Other",
                last_name="Seller",
                email=f"os-{seller_id}@example.test",
                role=RoleType.MERCHANT,
                email_verified=True,
                is_active=True,
            )
        )
        db.flush()
        db.add(
            Store(
                id=store_id,
                owner_id=seller_id,
                store_name="Blocker Store",
                address="Akure",
                location="Akure",
                store_status=StoreStatus.ACTIVE,
            )
        )
        db.flush()
        db.add(
            CheckoutReview(
                id=review_id,
                buyer_id=uid,
                store_id=store_id,
                client_id=uuid4(),
                request={},
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.add(
            CheckoutOrder(
                id=order_id,
                reference=f"MP-DEL-{uuid4().hex[:8]}",
                buyer_id=uid,
                store_id=store_id,
                review_id=review_id,
                client_id=uuid4(),
                fingerprint=uuid4().hex,
                status="payment_pending",
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )

    client, headers = _browser_client(isolated_db, uid)
    try:
        # Wrong password rejected
        assert (
            client.post(
                "/api/v1/user/delete-account",
                json={"confirmation": "DELETE", "password": "wrong"},
                headers=headers,
            ).status_code
            == 403
        )
        # Blocked by open payment_pending order
        assert (
            client.post(
                "/api/v1/user/delete-account",
                json={"confirmation": "DELETE", "password": password},
                headers=headers,
            ).status_code
            == 409
        )
        # Settle order to cancelled -> clean deletion succeeds
        with isolated_db.begin() as db:
            db.get(CheckoutOrder, order_id).status = "cancelled"
        ok = client.post(
            "/api/v1/user/delete-account",
            json={"confirmation": "DELETE", "password": password},
            headers=headers,
        )
        assert ok.status_code == 200
        assert ok.json()["deleted"] is True
    finally:
        client.close()

    with isolated_db() as db:
        deleted = db.get(User, uid)
        assert deleted.deleted_at is not None
        assert deleted.is_active is False
        assert deleted.first_name == "Deleted"
        assert deleted.email.endswith("@deleted.martsplaza.local")
        assert (
            db.scalars(
                select(BrowserSession).where(
                    BrowserSession.user_id == uid, BrowserSession.revoked_at.is_(None)
                )
            ).all()
            == []
        )


def test_expire_for_variant_helper_is_callable_and_bounded(isolated_db):
    # Sanity check when no active expired reservations exist for a variant
    assert reservations.expire_for_variant(isolated_db(), uuid4()) == 0
