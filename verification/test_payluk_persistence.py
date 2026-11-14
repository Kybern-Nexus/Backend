"""Real PostgreSQL ownership, concurrency and encrypted callback intake tests."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
from threading import Event
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError

from main import app
from verification.test_durable_jobs import work  # noqa: F401
from api.infrastructure import payluk_http
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_customers import CustomerIdentity, PaylukUnavailable
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.infrastructure.payluk_persistence import (
    customer_binding, intake_binding, onboard_customer, read_notification, record_notification,
)
from api.infrastructure.payluk_webhooks import InvalidPaylukWebhook
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def account(work):
    factory, user_id, _, _ = work
    config = settings.model_copy(update={
        "PAYLUK_MERCHANT_ID": uuid4().int % 1000000000 + 1,
        "PAYLUK_SECRET_KEY": SecretStr("sk_test_synthetic"),
        "PAYLUK_PUBLIC_KEY": SecretStr("pk_test_synthetic"),
        "PAYLUK_PROFILE_BINDING_KEY": SecretStr("synthetic-payluk-profile-binding-key-only"),
        "PAYLUK_ENCRYPTION_KEYS": SecretStr(json.dumps({"v1": base64.b64encode(b"1" * 32).decode()})),
        "PAYLUK_STAGING_ONBOARDING_ENABLED": True,
        "PAYLUK_STAGING_WEBHOOK_ENABLED": True,
    })
    with factory.begin() as db:
        user = db.get(User, user_id)
        user.first_name, user.last_name = "Synthetic", "Payluk"
        user.phone, user.email_verified = "08000000001", True
    try:
        yield factory, user_id, config
    finally:
        with factory.begin() as db:
            db.execute(delete(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == user_id))
            db.execute(delete(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID))


class Adapter:
    def __init__(self, account, *, timeout=False):
        self.factory, self.user_id, self.config = account
        self.timeout, self.identity = timeout, None
        self.posts = 0
        self.before_create = None

    def lookup(self, profile):
        return self.identity

    def create_once(self, profile):
        self.posts += 1
        # A separate connection must see the durable claim before the POST.
        with self.factory() as db:
            row = db.scalar(select(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == self.user_id))
            assert row and row.state == "claimed"
            assert "08000000001" not in row.encrypted_profile
        if self.before_create:
            self.before_create()
        self.identity = CustomerIdentity("a" * 24, True, True, True)
        if self.timeout:
            raise PaylukUnavailable()
        return self.identity

    def verify(self, identity, profile):
        return self.identity or identity


def onboard(account, adapter, **changes):
    factory, user_id, config = account
    args = dict(actor_id=user_id, user_id=user_id, consent_version="payluk-profile-v1", config=config, adapter=adapter)
    args.update(changes)
    return onboard_customer(factory, **args)


def test_customer_mapping_commits_fence_encrypts_profile_and_reuses_one_customer(account):
    factory, user_id, config = account
    adapter = Adapter(account)
    assert onboard(account, adapter) == {"state": "verified"}
    assert onboard(account, adapter) == {"state": "verified"}
    assert adapter.posts == 1
    with factory() as db:
        rows = list(db.scalars(select(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == user_id)))
        assert len(rows) == 1
        row = rows[0]
        assert row.merchant_id == config.PAYLUK_MERCHANT_ID
        assert row.consent_version == "payluk-profile-v1" and row.consent_at
        assert row.customer_id == "a" * 24 and row.verified_at
        profile = json.loads(open_payload(row.encrypted_profile, customer_binding(row), config))
        assert profile["phone"] == "08000000001"
        assert profile["email"] == db.get(User, user_id).email


def test_timeout_and_absent_lookup_never_repeat_a_create(account):
    adapter = Adapter(account, timeout=True)
    assert onboard(account, adapter)["state"] == "reconciliation_required"
    identity, adapter.identity = adapter.identity, None
    assert onboard(account, adapter)["state"] == "reconciliation_required"
    assert adapter.posts == 1
    adapter.identity = identity
    assert onboard(account, adapter)["state"] == "verified"
    assert adapter.posts == 1


def test_concurrent_onboarding_has_one_irreversible_create(account):
    adapter = Adapter(account)
    started, release = Event(), Event()

    def pause():
        started.set()
        assert release.wait(10)

    adapter.before_create = pause
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(onboard, account, adapter)
        assert started.wait(10)
        try:
            second = pool.submit(onboard, account, adapter).result(timeout=10)
            assert second["state"] == "reconciliation_required"
        finally:
            release.set()
        assert first.result(timeout=10)["state"] == "verified"
    assert adapter.posts == 1


@pytest.mark.parametrize("changes", [
    {"actor_id": uuid4()}, {"consent_version": ""},
])
def test_other_actor_or_missing_consent_never_claims_or_contacts_provider(account, changes):
    adapter = Adapter(account)
    with pytest.raises(ValueError):
        onboard(account, adapter, **changes)
    with account[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == account[1])) == 0
    assert adapter.posts == 0


@pytest.mark.parametrize("field,value", [("email_verified", False), ("is_active", False)])
def test_inactive_or_unverified_account_never_onboards(account, field, value):
    with account[0].begin() as db:
        setattr(db.get(User, account[1]), field, value)
    adapter = Adapter(account)
    with pytest.raises(ValueError):
        onboard(account, adapter)
    assert adapter.posts == 0


def test_changed_profile_is_frozen_for_review_and_never_resent(account):
    adapter = Adapter(account)
    assert onboard(account, adapter)["state"] == "verified"
    with account[0].begin() as db:
        db.get(User, account[1]).phone = "08000000002"
    assert onboard(account, adapter)["state"] == "review_required"
    assert adapter.posts == 1


def test_incomplete_phone_and_disabled_provider_never_claim_a_customer(account):
    adapter = Adapter(account)
    with account[0].begin() as db:
        db.get(User, account[1]).phone = None
    assert onboard(account, adapter)["state"] == "profile_required"
    disabled = account[2].model_copy(update={"PAYLUK_STAGING_ONBOARDING_ENABLED": False})
    with pytest.raises(ValueError):
        onboard(account, adapter, config=disabled)
    assert adapter.posts == 0


def test_insufficient_merchant_permissions_require_review(account):
    with account[0].begin() as db:
        db.get(User, account[1]).role = RoleType.MERCHANT
    adapter = Adapter(account)
    adapter.identity = CustomerIdentity("a" * 24, True, True, False)
    assert onboard(account, adapter)["state"] == "review_required"
    assert adapter.posts == 0


def test_a_provider_customer_cannot_be_claimed_by_another_local_user(account):
    adapter = Adapter(account)
    assert onboard(account, adapter)["state"] == "verified"
    other_id = uuid4()
    with account[0].begin() as db:
        db.add(User(id=other_id, first_name="Other", last_name="Synthetic",
                    email=f"{other_id}@example.test", phone="08000000002",
                    role=RoleType.BUYER, email_verified=True))
    try:
        # Even an erroneous provider adapter response cannot violate ownership.
        assert onboard(account, adapter, actor_id=other_id, user_id=other_id)["state"] == "review_required"
        with account[0]() as db:
            owned = db.scalar(select(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == account[1]))
            rejected = db.scalar(select(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == other_id))
            assert owned.customer_id == "a" * 24 and owned.state == "verified"
            assert rejected.customer_id is None and rejected.state == "review"
    finally:
        with account[0].begin() as db:
            db.execute(delete(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == other_id))
            db.execute(delete(User).where(User.id == other_id))


def test_profile_changed_during_provider_call_retains_known_identity_for_review(account):
    adapter = Adapter(account)

    def edit():
        with account[0].begin() as db:
            db.get(User, account[1]).last_name = "Changed"

    adapter.before_create = edit
    assert onboard(account, adapter)["state"] == "review_required"
    with account[0]() as db:
        row = db.scalar(select(PaylukCustomerBinding).where(PaylukCustomerBinding.user_id == account[1]))
        assert row.customer_id == adapter.identity.customer_id
        original = json.loads(open_payload(row.encrypted_profile, customer_binding(row), account[2]))
        assert original["lastname"] == "Payluk"


def payload(config, *, event="payment.escrow.success", **changes):
    return json.dumps({"event": event, "timestamp": "2026-11-13T12:00:00Z", "data": {
        "id": "b" * 24, "reference": "synthetic-checkout", "environment": "test",
        "merchantId": config.PAYLUK_MERCHANT_ID, "customerId": "a" * 24,
        "creditType": "debit", "amount": 1000, "private": "private-bank-details", **changes,
    }}).encode()


def signature(config, raw):
    return hmac.new(config.PAYLUK_SECRET_KEY.get_secret_value().encode(), raw, hashlib.sha512).hexdigest()


def receive(account, raw=None):
    raw = raw or payload(account[2])
    return record_notification(account[0], raw_body=raw, signature=signature(account[2], raw), config=account[2])


def test_callback_intake_is_encrypted_durable_and_replayed_without_duplicate_work(account):
    raw = payload(account[2])
    assert receive(account, raw) == {"status": "recorded"}
    # Same data with changed envelope time/JSON formatting remains a duplicate.
    data = json.loads(raw)
    data["timestamp"] = "2026-11-13T12:10:00Z"
    assert receive(account, json.dumps(data, indent=2).encode()) == {"status": "recorded"}
    with account[0]() as db:
        rows = list(db.scalars(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)))
        assert len(rows) == 1 and rows[0].duplicates == 1 and rows[0].state == "pending"
        assert "private-bank-details" not in rows[0].encrypted_payload
        assert read_notification(rows[0], account[2]) == raw


def test_concurrent_duplicate_callbacks_store_one_notification(account):
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(result == {"status": "recorded"} for result in pool.map(lambda _: receive(account), range(4)))
    with account[0]() as db:
        rows = list(db.scalars(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)))
        assert len(rows) == 1 and rows[0].duplicates == 3


def test_changed_semantic_event_is_quarantined_and_reversal_is_a_separate_event(account):
    receive(account)
    receive(account, payload(account[2], amount=900))
    receive(account, payload(account[2], reference="changed-reference"))
    receive(account, payload(account[2], event="payment.escrow.reversed"))
    with account[0]() as db:
        rows = list(db.scalars(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)))
        assert len(rows) == 4
        assert {r.state for r in rows if r.event.endswith("success")} == {"review"}
        assert next(r for r in rows if r.event.endswith("reversed")).state == "pending"


def test_future_events_are_recorded_as_ignored_and_bad_ownership_is_rejected(account):
    receive(account, payload(account[2], event="payment.future.success", id={"future": True}, reference=42))
    with pytest.raises(InvalidPaylukWebhook):
        receive(account, payload(account[2], merchantId=account[2].PAYLUK_MERCHANT_ID + 1))
    with account[0]() as db:
        rows = list(db.scalars(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)))
        assert len(rows) == 1 and rows[0].state == "ignored"


def test_encrypted_payload_cannot_be_swapped_or_read_under_another_merchant(account):
    receive(account)
    receive(account, payload(account[2], id="c" * 24, reference="other"))
    with account[0]() as db:
        rows = list(db.scalars(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)))
        rows[0].encrypted_payload = rows[1].encrypted_payload
        with pytest.raises(ValueError, match="content is unavailable"):
            read_notification(rows[0], account[2])
        wrong = account[2].model_copy(update={"PAYLUK_MERCHANT_ID": account[2].PAYLUK_MERCHANT_ID + 1})
        with pytest.raises(ValueError):
            read_notification(rows[1], wrong)


def test_key_rotation_keeps_old_records_readable_only_while_the_old_key_is_retained(account):
    receive(account)
    values = json.loads(account[2].PAYLUK_ENCRYPTION_KEYS.get_secret_value())
    values["v2"] = base64.b64encode(b"2" * 32).decode()
    rotated = account[2].model_copy(update={"PAYLUK_ACTIVE_KEY_ID": "v2", "PAYLUK_ENCRYPTION_KEYS": SecretStr(json.dumps(values))})
    without_old = rotated.model_copy(update={"PAYLUK_ENCRYPTION_KEYS": SecretStr(json.dumps({"v2": values["v2"]}))})
    with account[0]() as db:
        row = db.scalar(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID))
        assert read_notification(row, rotated) == payload(account[2])
        with pytest.raises(ValueError, match="content is unavailable"):
            read_notification(row, without_old)


def test_callback_endpoint_commits_before_202_and_never_returns_private_data(account, monkeypatch):
    monkeypatch.setattr(payluk_http, "settings", account[2])
    monkeypatch.setattr(payluk_http.database, "SessionLocal", account[0])
    raw = payload(account[2])
    browser = TestClient(app)
    response = browser.post("/api/v1/integrations/payluk/staging/webhook", content=raw,
                            headers={"Content-Type": "application/json", "x-payluk-signature": signature(account[2], raw)})
    browser.close()
    assert response.status_code == 202 and response.json() == {"status": "recorded"}
    assert response.headers["cache-control"] == "no-store, private"
    with account[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)) == 1


def test_intake_database_failure_is_not_acknowledged(account, monkeypatch):
    class Offline:
        def begin(self):
            raise OperationalError("hidden", {}, Exception("private-database-error"))

    monkeypatch.setattr(payluk_http, "settings", account[2])
    monkeypatch.setattr(payluk_http.database, "SessionLocal", Offline())
    raw = payload(account[2])
    response = TestClient(app).post("/api/v1/integrations/payluk/staging/webhook", content=raw,
        headers={"Content-Type": "application/json", "x-payluk-signature": signature(account[2], raw)})
    assert response.status_code == 503 and "private-database-error" not in response.text


def test_commit_failure_rolls_back_intake_before_any_acknowledgement(account, monkeypatch):
    from contextlib import contextmanager

    class FailCommit:
        @contextmanager
        def begin(self):
            with account[0].begin() as db:
                yield db
                raise OperationalError("hidden", {}, Exception("private commit failure"))

    monkeypatch.setattr(payluk_http, "settings", account[2])
    monkeypatch.setattr(payluk_http.database, "SessionLocal", FailCommit())
    raw = payload(account[2])
    response = TestClient(app).post("/api/v1/integrations/payluk/staging/webhook", content=raw,
        headers={"Content-Type": "application/json", "x-payluk-signature": signature(account[2], raw)})
    assert response.status_code == 503 and "private commit failure" not in response.text
    with account[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == account[2].PAYLUK_MERCHANT_ID)) == 0


@pytest.mark.parametrize("mode", ["disabled", "invalid_signature", "oversized", "duplicate_signature", "wrong_media"])
def test_callback_request_boundary_rejects_untrusted_requests_without_writes(account, monkeypatch, mode):
    config = account[2].model_copy(update={"PAYLUK_STAGING_WEBHOOK_ENABLED": mode != "disabled"})
    monkeypatch.setattr(payluk_http, "settings", config)
    raw = payload(config) if mode != "oversized" else b"x" * 65537
    headers = [("Content-Type", "text/plain" if mode == "wrong_media" else "application/json"),
               ("x-payluk-signature", "0" * 128 if mode == "invalid_signature" else signature(config, raw))]
    if mode == "duplicate_signature":
        headers.append(("x-payluk-signature", signature(config, raw)))
    response = TestClient(app).post("/api/v1/integrations/payluk/staging/webhook", content=raw, headers=headers)
    assert response.status_code == {"disabled": 404, "invalid_signature": 401, "oversized": 413,
                                    "duplicate_signature": 401, "wrong_media": 415}[mode]
    with account[0]() as db:
        assert db.scalar(select(func.count()).select_from(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID)) == 0


def test_discovery_http_stores_encrypted_review_without_jobs_or_scope_adoption(account, monkeypatch):
    from api.infrastructure.jobs.models import OutboxEvent
    from api.infrastructure.payluk_execution_models import PaylukVerification
    factory, _, original = account
    config = original.model_copy(update={
        "PAYLUK_MERCHANT_ID": 0,
        "PAYLUK_STAGING_ONBOARDING_ENABLED": False,
        "PAYLUK_STAGING_WEBHOOK_ENABLED": False,
        "PAYLUK_STAGING_RECONCILIATION_ENABLED": False,
        "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED": True,
    })
    raw = payload(original)
    monkeypatch.setattr(payluk_http, "settings", config)
    monkeypatch.setattr(payluk_http.database, "SessionLocal", factory)
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(OutboxEvent))
    client = TestClient(app)
    headers={"Content-Type":"application/json", "x-payluk-signature":signature(config, raw)}
    assert client.post("/api/v1/integrations/payluk/staging/webhook",content=raw,headers=headers).status_code == 202
    assert client.post("/api/v1/integrations/payluk/staging/webhook",content=raw,headers=headers).status_code == 202
    assert config.PAYLUK_MERCHANT_ID == 0
    with factory() as db:
        row = db.scalar(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id==original.PAYLUK_MERCHANT_ID))
        assert row.state == "review" and row.duplicates == 1
        assert raw.decode() not in row.encrypted_payload
        assert open_payload(row.encrypted_payload, intake_binding(row), config) == raw
        assert db.scalar(select(func.count()).select_from(PaylukVerification).where(PaylukVerification.intake_id==row.id)) == 0
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == before
    rejected=client.post("/api/v1/integrations/payluk/staging/webhook",content=raw,headers={"Content-Type":"application/json","x-payluk-signature":"0"*128})
    assert rejected.status_code == 401


def test_discovery_cannot_be_combined_with_operational_intake(account):
    from api.infrastructure.payluk_persistence import staging_config
    with pytest.raises(ValueError):
        staging_config(account[2].model_copy(update={"PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED":True}), "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED")


def test_discovery_replay_quarantines_existing_pending_notification(account):
    factory, _, original = account
    raw = payload(original)
    record_notification(factory,raw_body=raw,signature=signature(original,raw),config=original)
    config=original.model_copy(update={"PAYLUK_MERCHANT_ID":0,"PAYLUK_STAGING_ONBOARDING_ENABLED":False,
        "PAYLUK_STAGING_WEBHOOK_ENABLED":False,"PAYLUK_STAGING_RECONCILIATION_ENABLED":False,
        "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED":True})
    record_notification(factory,raw_body=raw,signature=signature(original,raw),config=config)
    with factory() as db:
        row=db.scalar(select(PaylukWebhookIntake).where(PaylukWebhookIntake.merchant_id==original.PAYLUK_MERCHANT_ID))
        assert row.state == "review" and row.duplicates == 1
