"""Sandbox entry points preserve real order ownership and one-submit financial fences."""

# ruff: noqa: F401
import asyncio
import base64
import copy
import json
from uuid import UUID, uuid4
from datetime import timedelta

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import delete, select, func

from verification.test_payment_stock_coordination import (
    scenario,
    prepared,
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
)
from api.infrastructure.jobs.models import (
    utcnow,
    OutboxEvent,
    PersistedDeadline,
    InboxReceipt,
    WorkReplayAudit,
)
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_checkout import CheckoutSession
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_persistence import user_profile, profile_digest
from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout as PaylukSandboxCheckout
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_session_models import PaylukSessionDispatch
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure import payluk_checkout_service as service
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def named_store(buyer_cart):
    ctx, _ = buyer_cart
    with ctx[0].begin() as db:
        db.get(Store, ctx[3]).name = "Synthetic market"


@pytest.fixture
def sandbox(scenario):
    ctx, order = scenario
    cfg = settings.model_copy(
        update={
            "PAYLUK_SANDBOX_CHECKOUT_ENABLED": True,
            "PAYLUK_MERCHANT_ID": 42,
            "PAYLUK_SECRET_KEY": SecretStr("sk_test_synthetic"),
            "PAYLUK_PUBLIC_KEY": SecretStr("pk_test_synthetic"),
            "PAYLUK_STAGING_RECONCILIATION_ENABLED": True,
            "PAYLUK_STAGING_ONBOARDING_ENABLED": True,
            "PAYLUK_STAGING_CAPTURE_ENABLED": True,
            "PAYLUK_STAGING_APPLY_ENABLED": True,
            "PAYLUK_PROFILE_BINDING_KEY": SecretStr(
                "synthetic-binding-profile-key-for-test"
            ),
            "PAYLUK_ENCRYPTION_KEYS": SecretStr(
                json.dumps({"v1": base64.b64encode(b"1" * 32).decode()})
            ),
        }
    )
    oid = UUID(order["id"])
    with ctx[0].begin() as db:
        for i, uid in enumerate([ctx[2], ctx[1]]):
            user = db.get(User, uid)
            user.first_name, user.last_name = (
                "Synthetic",
                "Buyer" if i == 0 else "Seller",
            )
            user.phone, user.email_verified = f"0800000000{i + 1}", True
            db.add(
                PaylukCustomerBinding(
                    id=uuid4(),
                    environment="test",
                    merchant_id=42,
                    user_id=uid,
                    profile_digest=profile_digest(user_profile(user), uid, cfg),
                    encrypted_profile="synthetic",
                    consent_version="synthetic",
                    consent_at=utcnow(),
                    customer_id=("b" if i == 0 else "c") * 24,
                    state="verified",
                    verified_at=utcnow(),
                )
            )
    try:
        yield ctx, oid, cfg
    finally:
        with ctx[0].begin() as db:
            aids = list(
                db.scalars(
                    select(PaymentAttempt.id).where(PaymentAttempt.order_id == oid)
                )
            )
            refs = [str(a) for a in aids]
            events = list(
                db.scalars(
                    select(OutboxEvent.id).where(
                        OutboxEvent.refs["attempt_id"].astext.in_(refs)
                    )
                )
            )
            db.execute(
                delete(PaylukCaptureCheckpoint).where(
                    PaylukCaptureCheckpoint.attempt_id.in_(aids)
                )
            )
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["attempt_id"].astext.in_(refs)
                )
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(
                delete(PaylukSandboxCheckout).where(
                    PaylukSandboxCheckout.order_id == oid
                )
            )
            db.execute(
                delete(PaylukSessionDispatch).where(
                    PaylukSessionDispatch.attempt_id.in_(aids)
                )
            )
            db.execute(
                delete(PaylukEscrowDispatch).where(
                    PaylukEscrowDispatch.attempt_id.in_(aids)
                )
            )
            db.execute(
                delete(PaylukOrderBinding).where(
                    PaylukOrderBinding.attempt_id.in_(aids)
                )
            )
            db.execute(
                delete(PaylukCustomerBinding).where(
                    PaylukCustomerBinding.user_id.in_([ctx[1], ctx[2]])
                )
            )
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id == 42))


class API:
    def __init__(self, sandbox):
        self.ctx, self.oid, self.cfg = sandbox
        self.creates = 0
        self.fail = False
        with self.ctx[0]() as db:
            order = db.get(CheckoutOrder, self.oid)
            self.data = dict(
                id="a" * 24,
                paymentToken="PY_sandbox",
                purpose=service.escrow_purpose(order),
                isSeller=True,
                whoPays="seller",
                settlementType="STANDARD",
                totalQuantity=1,
                maxDelivery=7,
                deliveryTimeline="days",
                state="AWAITING_PAYMENT",
                status="PENDING",
                amount=order.snapshot["known_total_minor"] // 100,
                additionalFee=0,
                fee=15,
            )

    async def create_standard(self, **kwargs):
        self.creates += 1
        with self.ctx[0]() as db:
            assert db.get(PaylukSandboxCheckout, self.oid).state == "submitting"
        if self.fail:
            raise TimeoutError()
        return CanonicalRecord(copy.deepcopy(self.data))

    async def escrow(self, token, *, customer_id):
        assert token == self.data["paymentToken"] and customer_id == "c" * 24
        return CanonicalRecord(copy.deepcopy(self.data))


class SessionAPI:
    async def create_session(self, **kwargs):
        return CheckoutSession("synthetic-private-session")


def advance(sandbox, api, *, buyer=None, config=None):
    ctx, oid, cfg = sandbox
    # Account pacing is tested separately; reset only the synthetic budget between phases.
    with ctx[0].begin() as db:
        db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id == 42))
    return asyncio.run(
        service.advance(
            ctx[0],
            buyer or ctx[2],
            oid,
            uuid4(),
            config or cfg,
            adapter=api,
            checkout_adapter=SessionAPI(),
        )
    )


def test_checkout_reuses_one_escrow_and_session_and_never_marks_paid_from_browser(
    sandbox,
):
    api = API(sandbox)
    assert advance(sandbox, api)["state"] == "preparing"
    assert advance(sandbox, api)["state"] == "preparing"
    result = advance(sandbox, api)
    assert result["state"] == "ready" and result["public_key"].startswith("pk_test_")
    assert advance(sandbox, api)["session"] == result["session"]
    assert api.creates == 1
    ctx, oid, cfg = sandbox
    with ctx[0]() as db:
        row = db.get(PaylukSandboxCheckout, oid)
        assert db.get(CheckoutOrder, oid).status == "payment_pending"
        assert db.get(PaylukCaptureCheckpoint, row.attempt_id).state == "pending"
        assert db.get(PaymentAttempt, row.attempt_id).quote["provider_fees"] == {
            db.get(CheckoutOrder, oid).snapshot["items"][0]["key"]: 1500
        }
        assert "PY_sandbox" not in row.encrypted_response


def test_unknown_create_is_never_retried(sandbox):
    api = API(sandbox)
    api.fail = True
    assert advance(sandbox, api)["state"] == "unknown"
    assert advance(sandbox, api)["state"] == "unknown"
    assert api.creates == 1


def test_nonowner_and_disabled_cannot_submit(sandbox):
    api = API(sandbox)
    with pytest.raises(HTTPException):
        advance(sandbox, api, buyer=uuid4())
    with pytest.raises(ValueError):
        advance(
            sandbox,
            api,
            config=sandbox[2].model_copy(
                update={"PAYLUK_SANDBOX_CHECKOUT_ENABLED": False}
            ),
        )
    assert api.creates == 0


def test_changed_canonical_amount_cannot_create_application_attempt(sandbox):
    api = API(sandbox)
    advance(sandbox, api)
    api.data["amount"] += 100
    with pytest.raises(ValueError):
        advance(sandbox, api)
    with sandbox[0][0]() as db:
        assert db.get(CheckoutOrder, sandbox[1]).status == "unpaid"
        assert (
            db.scalar(
                select(func.count())
                .select_from(PaymentAttempt)
                .where(PaymentAttempt.order_id == sandbox[1])
            )
            == 0
        )


def test_profile_changes_block_resume_without_second_escrow(sandbox):
    api = API(sandbox)
    advance(sandbox, api)
    with sandbox[0][0].begin() as db:
        db.get(User, sandbox[0][2]).phone = "08000000003"
    with pytest.raises(HTTPException):
        advance(sandbox, api)
    assert api.creates == 1


def test_mixed_credentials_never_reach_provider(sandbox):
    api = API(sandbox)
    with pytest.raises(ValueError):
        advance(
            sandbox,
            api,
            config=sandbox[2].model_copy(
                update={"PAYLUK_SECRET_KEY": SecretStr("sk_live_forbidden")}
            ),
        )
    assert api.creates == 0


def test_cookie_route_requires_csrf_and_exact_test_acknowledgement(
    sandbox, monkeypatch
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from api.infrastructure import payluk_checkout_http as http
    from api.infrastructure.identity.http import current_user
    from api.v1.database.db import get_db
    from api.infrastructure.identity.limiting import BrowserRateLimit

    ctx, oid, cfg = sandbox
    app = FastAPI()
    app.include_router(http.router, prefix="/api/v1/commerce/payluk")
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=ctx[2])

    def database():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database
    for route in app.routes:
        if hasattr(route, "dependant"):
            for dep in route.dependant.dependencies:
                if isinstance(dep.call, BrowserRateLimit):
                    app.dependency_overrides[dep.call] = lambda: None
    monkeypatch.setattr(http, "settings", cfg)
    monkeypatch.setattr(http, "SessionLocal", ctx[0])
    api = API(sandbox)
    original = service.advance

    async def run(factory, buyer, order, client, config):
        return await original(factory, buyer, order, client, config, adapter=api)

    monkeypatch.setattr(service, "advance", run)

    def csrf(request, db):
        if request.headers.get("X-CSRF-Token") != "synthetic-csrf":
            raise HTTPException(403, "CSRF check failed")

    monkeypatch.setattr(http, "check_csrf", csrf)
    with TestClient(app) as client:
        path = f"/api/v1/commerce/payluk/orders/{oid}/continue"
        body = {"client_id": str(uuid4()), "acknowledged": True}
        assert client.post(path, json=body).status_code == 403
        headers = {"X-CSRF-Token": "synthetic-csrf"}
        assert (
            client.post(
                path, json={**body, "acknowledged": False}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(path, json={**body, "amount": 1}, headers=headers).status_code
            == 422
        )
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == 200 and response.json()["state"] == "preparing"
        assert "sk_test" not in response.text and "PY_sandbox" not in response.text
        assert "no-store" in response.headers["cache-control"]
    assert api.creates == 1


@pytest.mark.skipif(
    __import__("os").getenv("MARTSPLAZA_PAYLUK_BROWSER") != "1",
    reason="Explicit Payluk sandbox browser opt-in required",
)
def test_browser_prepares_bound_checkout_without_accepting_widget_success(
    sandbox, monkeypatch
):
    import os
    import socket
    import subprocess
    import threading
    import time
    from pathlib import Path
    import uvicorn
    from fastapi import FastAPI
    import api.v1.utils.config as configuration
    from api.infrastructure.identity import http as auth, sessions
    from api.infrastructure.identity.limiting import BrowserRateLimit
    from api.infrastructure import payluk_checkout_http as http
    from api.v1.app.router.routers import api_router
    from api.v1.database.db import get_db

    ctx, oid, cfg = sandbox
    cfg = cfg.model_copy(update={"CORS_ORIGINS": ["http://127.0.0.1:3011"]})
    monkeypatch.setattr(auth, "settings", cfg)
    monkeypatch.setattr(configuration, "settings", cfg)
    monkeypatch.setattr(http, "settings", cfg)
    monkeypatch.setattr(http, "SessionLocal", ctx[0])
    api = API(sandbox)
    original = service.advance

    async def run(factory, buyer, order, client, config):
        with factory.begin() as db:
            db.execute(delete(PaylukAPIBudget).where(PaylukAPIBudget.merchant_id == 42))
        return await original(
            factory,
            buyer,
            order,
            client,
            config,
            adapter=api,
            checkout_adapter=SessionAPI(),
        )

    monkeypatch.setattr(service, "advance", run)
    app = FastAPI()
    app.include_router(api_router)
    # Included routers in current FastAPI resolve some dependencies lazily.
    app.dependency_overrides[http.limit] = lambda: None
    from api.infrastructure.clients import create_redis_client
    from api.v1.app.cart.managers import cart_manager

    monkeypatch.setattr(cart_manager, "response", create_redis_client(cfg))

    def database():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database

    def limits(dependant):
        for dep in dependant.dependencies:
            if isinstance(dep.call, BrowserRateLimit):
                app.dependency_overrides[dep.call] = lambda: None
            limits(dep)

    for route in app.routes:
        if hasattr(route, "dependant"):
            limits(route.dependant)
    with ctx[0].begin() as db:
        pair = sessions.create(db, db.get(User, ctx[2]), cfg)
        data = {
            "cookieName": sessions.cookie_names(cfg)["access"],
            "access": pair.access,
            "order": str(oid),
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
    logs = artifacts / "payluk-test-browser-server.log"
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
                ["node", "e2e/payluk-test-runtime.mjs"],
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

    assert api.creates == 1


def test_concurrent_click_during_provider_post_observes_committed_claim(sandbox):
    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        class DelayedAPI(API):
            async def create_standard(self, **kwargs):
                started.set()
                await release.wait()
                return await super().create_standard(**kwargs)

        api = DelayedAPI(sandbox)
        ctx, oid, cfg = sandbox
        first = asyncio.create_task(
            service.advance(ctx[0], ctx[2], oid, uuid4(), cfg, adapter=api)
        )
        await asyncio.wait_for(started.wait(), 5)
        try:
            second = await service.advance(
                ctx[0], ctx[2], oid, uuid4(), cfg, adapter=api
            )
            assert second["state"] == "submitting"
        finally:
            release.set()
        assert (await first)["state"] == "preparing"
        assert api.creates == 1

    asyncio.run(run())


def test_unfunded_escrow_claim_survives_unpaid_order_retention(sandbox):
    from api.modules.commerce import retention

    api = API(sandbox)
    advance(sandbox, api)
    with sandbox[0][0].begin() as db:
        order = db.get(CheckoutOrder, sandbox[1])
        order.status = "cancelled"
        result = retention.cleanup(
            db, now=order.expires_at + timedelta(days=31), dry_run=False
        )
        assert result["unpaid_orders"] == 0
        assert service.orders.output(order, db=db)['retention_expires_at'] is None
        assert db.get(PaylukSandboxCheckout, sandbox[1]) is not None


def test_application_deployment_mode_does_not_change_test_provider_flow(sandbox):
    api = API(sandbox)
    result = advance(sandbox, api, config=sandbox[2].model_copy(update={"ENVIRONMENT": "production"}))
    assert result["state"] == "preparing"
    assert api.creates == 1


def test_live_mode_uses_identical_checkout_and_seals_live_scope(sandbox):
    ctx, oid, cfg = sandbox
    cfg = cfg.model_copy(update={
        "PAYLUK_SECRET_KEY": SecretStr("sk_live_synthetic"),
        "PAYLUK_PUBLIC_KEY": SecretStr("pk_live_synthetic"),
        "PAYLUK_API_BASE_URL": "https://api.payluk.ng",
        "PAYLUK_CHECKOUT_BASE_URL": "https://live.payluk.ng",
        "PAYLUK_FINANCIAL_TERMS_ACCEPTED": True,
    })
    with ctx[0].begin() as db:
        for binding in db.scalars(select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.user_id.in_([ctx[1], ctx[2]]))):
            binding.environment = "live"
            user = db.get(User, binding.user_id)
            binding.profile_digest = profile_digest(user_profile(user), user.id, cfg)
    api = API((ctx, oid, cfg))
    api.data["environment"] = "live"
    assert advance(sandbox, api, config=cfg)["state"] == "preparing"
    assert advance(sandbox, api, config=cfg)["state"] == "preparing"
    result = advance(sandbox, api, config=cfg)
    assert result["state"] == "ready" and result["public_key"] == "pk_live_synthetic"
    assert advance(sandbox, api, config=cfg)["session"] == result["session"]
    assert api.creates == 1
    from api.infrastructure.payluk_order_models import PaylukOrderBinding
    with ctx[0]() as db:
        checkout = db.get(PaylukSandboxCheckout, oid)
        assert db.get(PaylukOrderBinding, checkout.attempt_id).environment == "live"
        assert db.get(CheckoutOrder, oid).status == "payment_pending"
