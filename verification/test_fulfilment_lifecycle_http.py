"""Real cookie/CSRF requests preserve private proof and durable abuse limits."""

# Imported fixture dependencies are intentionally registered in this module.
# ruff: noqa: F401
from contextlib import ExitStack
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from api.infrastructure.identity import sessions
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.modules.commerce import orders_http, shipment_http
from api.modules.commerce.ledger import item_balances
from api.modules.commerce.shipment_models import FulfilmentControl, LifecycleEvent
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.database import db as database
from api.v1.utils.config import settings
from verification.test_commerce_ledger import observe
from verification.test_fulfilment_lifecycle import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration
BASE = "/api/v1/commerce/fulfilments"


def command(revision=0, **fields):
    return {"client_id": str(uuid4()), "expected_revision": revision, **fields}


@pytest.fixture
def lifecycle_http(request):
    """Do not override authentication: every principal uses a real persisted session."""
    funded_scope = request.getfixturevalue("funded")
    ctx, order, *_ = funded_scope
    foreign_id = uuid4()
    issued = []
    app = FastAPI()
    app.add_middleware(BrowserBoundary)
    app.include_router(auth_router)
    app.include_router(shipment_http.router)
    app.include_router(orders_http.router)

    def session():
        with ctx[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    with ctx[0].begin() as db:
        db.add(
            User(
                id=foreign_id,
                email=f"fulfilment-http-{foreign_id}@example.test",
                first_name="Synthetic",
                last_name="Other buyer",
                role=RoleType.BUYER,
                email_verified=True,
            )
        )
    try:
        with ExitStack() as stack:
            clients = {}
            for actor, user_id in [
                ("merchant", ctx[1]),
                ("buyer", ctx[2]),
                ("foreign", foreign_id),
            ]:
                with ctx[0].begin() as db:
                    pair = sessions.create(db, db.get(User, user_id), settings)
                    issued.append(pair.session_id)
                client = stack.enter_context(
                    TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]})
                )
                names = sessions.cookie_names(settings)
                client.cookies.set(names["access"], pair.access)
                client.cookies.set(names["refresh"], pair.refresh)
                client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()[
                    "csrf_token"
                ]
                clients[actor] = client
            anonymous = stack.enter_context(
                TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]})
            )
            yield SimpleNamespace(
                ctx=ctx,
                funded=funded_scope,
                order=order,
                ident=UUID(order["id"]),
                clients=clients,
                anonymous=anonymous,
            )
    finally:
        with ctx[0].begin() as db:
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id.in_(issued)
                )
            )
            db.execute(delete(BrowserSession).where(BrowserSession.id.in_(issued)))
            db.execute(delete(User).where(User.id == foreign_id))


def post(api, actor, path, value):
    side = "buyer" if actor == "foreign" else actor
    return api.clients[actor].post(f"{BASE}/{side}/{api.ident}/{path}", json=value)


def packed_and_ready(api):
    packed = post(api, "merchant", "pack", command(selection_checked=True, packed=True))
    assert packed.status_code == 200
    ready = post(api, "merchant", "ready", command())
    assert ready.status_code == 200
    return ready.json()["tracking"]


def issue_code(api):
    packed_and_ready(api)
    noticed = post(api, "buyer", "notice", command(1))
    assert noticed.status_code == 200
    body = command(2)
    response = post(api, "buyer", "code", body)
    assert response.status_code == 200
    return response.json()["code"], body, response


def test_cookie_and_csrf_boundary_rejects_mutations_before_any_event(lifecycle_http):
    api = lifecycle_http
    target = f"{BASE}/merchant/{api.ident}/ready"
    assert api.anonymous.post(target, json=command()).status_code == 401
    merchant = api.clients["merchant"]
    token = merchant.headers.pop("X-CSRF-Token")
    try:
        denied = merchant.post(target, json=command())
        assert denied.status_code == 403
        assert "no-store" in denied.headers["cache-control"]
    finally:
        merchant.headers["X-CSRF-Token"] = token
    assert (
        merchant.post(
            target, json=command(), headers={"Origin": "https://untrusted.example"}
        ).status_code
        == 403
    )
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident) is None
        assert (
            db.scalar(
                select(func.count())
                .select_from(LifecycleEvent)
                .where(LifecycleEvent.order_id == api.ident)
            )
            == 0
        )


def test_code_is_only_issued_to_buyer_and_never_reappears_in_order_or_audit(
    lifecycle_http,
):
    api = lifecycle_http
    secret, original, response = issue_code(api)
    assert len(secret) == 8 and secret.isdigit()
    assert "no-store" in response.headers["cache-control"]
    assert "Cookie" in response.headers["vary"]
    for actor in ["merchant", "foreign"]:
        # Neither the seller nor another buyer can impersonate the order's buyer.
        denied = api.clients[actor].post(
            f"{BASE}/buyer/{api.ident}/code", json=command(3)
        )
        assert denied.status_code == 404 and secret not in denied.text
    merchant = api.clients["merchant"].get(f"{BASE}/merchant/{api.ident}")
    buyer = api.clients["buyer"].get(f"/api/v1/commerce/orders/{api.ident}")
    assert merchant.status_code == buyer.status_code == 200
    assert secret not in merchant.text and secret not in buyer.text
    assert (
        api.clients["foreign"].get(f"/api/v1/commerce/orders/{api.ident}").status_code
        == 404
    )
    # Replaying an issuance never returns the secret a second time.
    replay = post(api, "buyer", "code", original)
    assert replay.status_code == 409 and secret not in replay.text
    with api.ctx[0]() as db:
        control = db.get(FulfilmentControl, api.ident)
        assert control.code_digest and control.code_digest != secret
        history = list(
            db.scalars(
                select(LifecycleEvent).where(LifecycleEvent.order_id == api.ident)
            )
        )
        assert len(history) == 3
        assert all(secret not in str(event.data) for event in history)
        assert all(secret not in event.fingerprint for event in history)


def test_foreign_and_wrong_role_requests_cannot_advance_owned_lifecycle(lifecycle_http):
    api = lifecycle_http
    packed_and_ready(api)
    for action in ["notice", "extension", "cancel", "code"]:
        extra = {"accept": True} if action == "extension" else {}
        denied = post(api, "foreign", action, command(1, **extra))
        assert denied.status_code == 404
    for actor in ["buyer", "foreign"]:
        denied = api.clients[actor].post(
            f"{BASE}/merchant/{api.ident}/handover",
            json=command(1, code="00000000"),
        )
        assert denied.status_code in {403, 404}
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident).revision == 1


def test_failed_code_errors_commit_budget_and_five_failures_lock_valid_code(
    lifecycle_http,
):
    api = lifecycle_http
    secret, _, _ = issue_code(api)
    wrong = "00000000" if secret != "00000000" else "11111111"
    for attempt in range(1, 6):
        response = post(api, "merchant", "handover", command(3, code=wrong))
        assert response.status_code == 400
        assert "no-store" in response.headers["cache-control"]
        with api.ctx[0]() as db:
            control = db.get(FulfilmentControl, api.ident)
            assert control.revision == 3
            assert control.failed_attempts == (attempt if attempt < 5 else 0)
            assert bool(control.verify_locked_until) == (attempt == 5)
    locked = post(api, "merchant", "handover", command(3, code=secret))
    assert locked.status_code == 429
    assert "no-store" in locked.headers["cache-control"]
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident).code_digest
        assert not db.scalar(
            select(LifecycleEvent.id).where(
                LifecycleEvent.order_id == api.ident,
                LifecycleEvent.kind == "handover_verified",
            )
        )


def test_valid_handover_and_exact_replay_record_one_proof_without_releasing_money(
    lifecycle_http,
):
    api = lifecycle_http
    secret, _, _ = issue_code(api)
    item_id = api.funded[4]
    with api.ctx[0]() as db:
        balances = item_balances(db, item_id)
    value = command(3, code=secret)
    confirmed = post(api, "merchant", "handover", value)
    assert confirmed.status_code == 200
    tracked = confirmed.json()["tracking"]
    assert tracked["handover_verified"] and tracked["release_clock_started"]
    assert tracked["confirmation_due_at"] and not tracked["actions"]
    assert secret not in confirmed.text
    repeated = post(api, "merchant", "handover", value)
    assert repeated.status_code == 200 and repeated.json() == confirmed.json()
    changed = post(api, "merchant", "handover", value | {"expected_revision": 4})
    assert changed.status_code == 409
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident).code_digest is None
        assert item_balances(db, item_id) == balances
        assert (
            db.scalar(
                select(func.count())
                .select_from(LifecycleEvent)
                .where(
                    LifecycleEvent.order_id == api.ident,
                    LifecycleEvent.kind == "handover_verified",
                )
            )
            == 1
        )
        proof = db.scalar(
            select(LifecycleEvent).where(
                LifecycleEvent.order_id == api.ident,
                LifecycleEvent.kind == "handover_verified",
            )
        )
        assert proof.data["item_ids"] == [str(item_id)]
        assert not proof.data["quality_accepted"] and not proof.data["funds_released"]


def test_schema_injection_strict_types_stale_revision_and_notice_replay(lifecycle_http):
    api = lifecycle_http
    for invalid in [
        command(store_id=str(api.ctx[3])),
        command(buyer_id=str(api.ctx[2])),
        command(expected_revision=True),
        command(paid_at="2020-01-01T00:00:00Z"),
        command(handover_verified=True),
    ]:
        assert post(api, "merchant", "ready", invalid).status_code == 422
    packed_and_ready(api)
    assert post(api, "buyer", "notice", command(0)).status_code == 409
    body = command(1)
    first = post(api, "buyer", "notice", body)
    assert first.status_code == 200
    replay = post(api, "buyer", "notice", body)
    assert replay.status_code == 200 and replay.json() == first.json()
    assert (
        post(api, "buyer", "notice", body | {"expected_revision": 2}).status_code == 409
    )
    assert (
        post(api, "merchant", "handover", command(2, code=12345678)).status_code == 422
    )
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident).revision == 2
        assert (
            db.scalar(
                select(func.count())
                .select_from(LifecycleEvent)
                .where(
                    LifecycleEvent.order_id == api.ident,
                    LifecycleEvent.kind == "notice",
                )
            )
            == 1
        )


def test_code_and_handover_are_unavailable_before_eligible_pickup_notice(
    lifecycle_http,
):
    api = lifecycle_http
    assert post(api, "buyer", "code", command()).status_code == 409
    assert post(api, "merchant", "ready", command()).status_code == 409
    packed_and_ready(api)
    assert post(api, "buyer", "code", command(1)).status_code == 409
    assert (
        post(api, "merchant", "handover", command(1, code="00000000")).status_code
        == 409
    )
    with api.ctx[0]() as db:
        assert db.get(FulfilmentControl, api.ident).failed_attempts == 0
        assert db.get(FulfilmentControl, api.ident).code_digest is None


def test_open_payment_recovery_blocks_code_and_handover_without_consuming_proof(
    lifecycle_http,
):
    api = lifecycle_http
    secret, _, _ = issue_code(api)
    ctx, _, _, observation, _ = api.funded
    observe(
        ctx,
        observation.model_copy(
            update={
                "event_id": str(uuid4()),
                "charge_id": "extra-http-" + str(uuid4()),
            }
        ),
    )
    assert post(api, "buyer", "code", command(3)).status_code == 409
    assert post(api, "merchant", "handover", command(3, code=secret)).status_code == 409
    detail = api.clients["merchant"].get(f"{BASE}/merchant/{api.ident}")
    assert detail.status_code == 200
    assert detail.json()["tracking"]["payment_blocked"]
    assert not detail.json()["tracking"]["handover_verified"]
    with ctx[0]() as db:
        control = db.get(FulfilmentControl, api.ident)
        assert control.revision == 3 and control.failed_attempts == 0
        assert control.code_digest is not None
