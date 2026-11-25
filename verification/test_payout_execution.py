"""Submission fences, lookup-only recovery and disabled browser payout boundary."""

# ruff: noqa: F401
import asyncio
from uuid import UUID, uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, func, delete
from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import payouts
from api.modules.commerce.payout_adapters import execute, PayoutExecutionUnavailable
from api.modules.commerce.payout_models import PayoutRequest
from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.infrastructure.identity.boundary import BrowserBoundary
from api.infrastructure.identity.http import router as auth_router
from api.modules.commerce.ledger_http import router
from api.v1.database import db as database
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.test_payouts import (
    eligible_scope as eligible_scope,
    available_scope as available_scope,
    payout_scope as payout_scope,
    reserve,
    observation,
    balances,
    assert_balanced,
    claim,
)
from verification.test_commerce_ledger import (
    funded as funded,
    scenario as scenario,
    prepared as prepared,
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
)

pytestmark = pytest.mark.integration


class FakeAdapter:
    def __init__(self, scope, result, *, timeout=False, missing=False):
        self.scope, self.result, self.provider = scope, result, scope.provider
        self.timeout, self.missing = timeout, missing
        self.submits = self.lookups = 0

    async def submit(self, request):
        self.submits += 1
        with self.scope.ctx[0]() as db:
            assert db.get(PayoutRequest, UUID(self.result["id"])).state == "submitting"
        assert self.result["fee_minor"] == request.fee_minor
        assert request.bank_net_minor + request.fee_minor == request.amount_minor
        assert request.beneficiary_token not in repr(request)
        if self.timeout:
            raise TimeoutError("Synthetic secret response must never be persisted")
        return observation(self.scope, self.result, observed_at=utcnow())

    async def lookup(self, reference):
        self.lookups += 1
        assert reference == self.result["reference"]
        return (
            None
            if self.missing
            else observation(self.scope, self.result, observed_at=utcnow())
        )


def test_timeout_keeps_processing_then_lookup_succeeds_without_resubmit(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    adapter = FakeAdapter(scope, result, timeout=True)
    before = balances(scope)
    first = asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
    assert first["state"] == "unknown" and balances(scope) == before
    second = asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
    assert (
        second["state"] == "succeeded" and adapter.submits == 1 and adapter.lookups == 1
    )
    assert balances(scope)["seller_processing"] == 0
    asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
    assert adapter.submits == 1 and adapter.lookups == 1
    assert_balanced(scope)


def test_crash_after_claim_and_empty_lookup_never_repeats_submission(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    adapter = FakeAdapter(scope, result, missing=True)
    for _ in range(2):
        current = asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
        assert current["state"] == "unknown"
    assert adapter.submits == 0 and adapter.lookups == 2
    assert balances(scope)["seller_processing"] == result["amount_minor"]


def test_disabled_or_wrong_provider_never_claims_submission(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)
    with pytest.raises(PayoutExecutionUnavailable):
        asyncio.run(execute(scope.ctx[0], UUID(result["id"])))
    adapter = FakeAdapter(scope, result)
    adapter.provider = "other_provider"
    with pytest.raises(PayoutExecutionUnavailable):
        asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
    with scope.ctx[0]() as db:
        assert db.get(PayoutRequest, UUID(result["id"])).state == "requested"
    assert adapter.submits == 0 and adapter.lookups == 0


def test_wrong_response_reference_cannot_mutate_another_payout(eligible_scope):
    scope = eligible_scope
    result = reserve(scope)

    class WrongAdapter(FakeAdapter):
        async def submit(self, request):
            self.submits += 1
            return observation(
                self.scope,
                self.result,
                reference="other-reference",
                observed_at=utcnow(),
            )

    adapter = WrongAdapter(scope, result)
    current = asyncio.run(execute(scope.ctx[0], UUID(result["id"]), adapter))
    assert (
        current["state"] == "unknown"
        and balances(scope)["seller_processing"] == result["amount_minor"]
    )


def test_public_payouts_are_owned_private_and_cannot_activate_verified_facts(
    eligible_scope,
    browser_redis_lifespan,
):
    scope = eligible_scope
    result = reserve(scope)
    app = FastAPI(lifespan=browser_redis_lifespan)
    app.add_middleware(BrowserBoundary)
    app.include_router(auth_router)
    app.include_router(router)

    def session():
        with scope.ctx[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    with scope.ctx[0].begin() as db:
        pair = sessions.create(db, db.get(User, scope.ctx[1]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get("/api/v1/commerce/payouts").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        payload = {"client_id": str(uuid4()), "amount_minor": 1000}
        assert client.post("/api/v1/commerce/payouts", json=payload).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf
        blocked = client.post("/api/v1/commerce/payouts", json=payload)
        assert (
            blocked.status_code == 422
            and "no-store" in blocked.headers["cache-control"]
        )
        assert (
            client.post(
                "/api/v1/commerce/payouts", json=payload | {"kyc_verified": True}
            ).status_code
            == 422
        )
        response = client.get("/api/v1/commerce/payouts")
        assert response.status_code == 200 and response.json()["total"] == 1
        assert (
            result["reference"] not in response.text
            and "synthetic-beneficiary-token" not in response.text
        )
        assert response.json()["items"][0]["reference"].startswith("MP-P-")
        assert not client.get("/api/v1/commerce/payouts/eligibility").json()[
            "withdrawals_enabled"
        ]
        with scope.ctx[0]() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(PayoutRequest)
                    .where(PayoutRequest.store_id == scope.ctx[3])
                )
                == 1
            )

    with scope.ctx[0].begin() as db:
        db.execute(
            delete(RefreshCredential).where(
                RefreshCredential.session_id == pair.session_id
            )
        )
        db.execute(delete(BrowserSession).where(BrowserSession.id == pair.session_id))


def test_new_current_beneficiary_invalidates_old_verified_bank_binding(eligible_scope):
    from datetime import timedelta
    from verification.test_payouts import attestation, attest, BENEFICIARY

    scope = eligible_scope
    later = scope.now + timedelta(seconds=2)
    fact = attestation(
        scope,
        beneficiary_token="synthetic-new-beneficiary",
        observed_at=scope.now + timedelta(seconds=1),
    )
    attest(scope, fact, now=later)
    with scope.ctx[0]() as db:
        assert (
            payouts.eligibility(
                db, scope.ctx[3], scope.provider, BENEFICIARY, now=later
            )
            is None
        )
        assert payouts.eligibility(
            db, scope.ctx[3], scope.provider, "synthetic-new-beneficiary", now=later
        )


def test_stale_terminal_failure_cannot_free_reserved_proceeds(eligible_scope):
    from datetime import timedelta
    from verification.test_payouts import observe as apply_observation

    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    apply_observation(
        scope,
        observation(
            scope, result, "pending", observed_at=scope.now + timedelta(seconds=3)
        ),
    )
    before = balances(scope)
    reply = apply_observation(scope, observation(scope, result, "failed"))
    assert reply["reconciliation_required"] and balances(scope) == before


@pytest.mark.parametrize("outcome", ["failed", "reversed"])
def test_only_confirmed_return_is_restored_when_provider_retains_fee(
    eligible_scope, outcome
):
    from datetime import timedelta
    from verification.test_payouts import observe as apply_observation

    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    if outcome == "reversed":
        apply_observation(scope, observation(scope, result, "succeeded"))
    fact = observation(
        scope,
        result,
        outcome,
        returned_minor=result["bank_net_minor"],
        observed_at=scope.now + timedelta(seconds=3),
    )
    answer = apply_observation(scope, fact)
    assert (
        answer["state"] == outcome
        and answer["returned_minor"] == result["bank_net_minor"]
    )
    assert balances(scope)["seller_available"] == scope.total - result["fee_minor"]
    assert balances(scope)["seller_processing"] == 0
    assert apply_observation(scope, fact) == answer
    assert_balanced(scope)


def test_failure_without_confirmed_return_amount_keeps_proceeds_reserved(
    eligible_scope,
):
    from datetime import timedelta
    from verification.test_payouts import observe as apply_observation

    scope = eligible_scope
    result = reserve(scope)
    assert claim(scope, result["id"])
    before = balances(scope)
    unknown = observation(scope, result, "failed", returned_minor=None)
    reply = apply_observation(scope, unknown)
    assert reply["restoration_pending"] and balances(scope) == before
    with scope.ctx[0].begin() as db:
        assert payouts.reconcile_failed(db, UUID(result["id"]))["restoration_pending"]
    confirmed = observation(
        scope,
        result,
        "failed",
        returned_minor=result["amount_minor"],
        observed_at=scope.now + timedelta(seconds=3),
    )
    assert not apply_observation(scope, confirmed)["restoration_pending"]
    assert balances(scope)["seller_available"] == scope.total


def test_one_payout_spans_two_paid_orders_and_conserves_partial_fee_return(
    eligible_scope,
):
    from datetime import timedelta
    from api.modules.commerce import service, checkout, orders, ledger
    from api.modules.commerce.ledger_models import LedgerItem
    from api.modules.commerce.payout_models import PayoutAllocation
    from verification.test_marketplace_cart import body
    from verification.test_fulfilment import command
    from verification.test_commerce_ledger import (
        begin,
        evidence,
        observe as payment_observe,
    )
    from verification.test_payouts import quote, observe as apply_observation

    scope = eligible_scope
    ctx = scope.ctx
    second_id, second_net = second_available(scope)
    scope.now = utcnow()
    gross = scope.total + second_net - 5000
    result = reserve(
        scope,
        payouts.Request(client_id=uuid4(), amount_minor=gross),
        quote(scope, gross),
    )
    with ctx[0]() as db:
        links = list(
            db.scalars(
                select(PayoutAllocation).where(
                    PayoutAllocation.payout_id == UUID(result["id"])
                )
            )
        )
        assert len(links) == 2 and sum(link.amount_minor for link in links) == gross
    assert claim(scope, result["id"])
    apply_observation(scope, observation(scope, result, "succeeded"))
    apply_observation(
        scope,
        observation(
            scope,
            result,
            "reversed",
            returned_minor=gross - result["fee_minor"],
            observed_at=scope.now + timedelta(seconds=3),
        ),
    )
    with ctx[0]() as db:
        values = [
            ledger.item_balances(db, item_id) for item_id in [scope.item_id, second_id]
        ]
        assert (
            sum(v["seller_available"] for v in values)
            == scope.total + second_net - result["fee_minor"]
        )
        assert all(v["seller_processing"] == 0 and min(v.values()) >= 0 for v in values)
    assert_balanced(scope)


def second_available(scope):
    from api.modules.commerce import service, checkout, orders, ledger
    from api.modules.commerce.ledger_models import LedgerItem
    from verification.test_marketplace_cart import body
    from verification.test_fulfilment import command
    from verification.test_commerce_ledger import (
        begin,
        evidence,
        observe as payment_observe,
    )

    ctx = scope.ctx
    with ctx[0].begin() as db:
        cart = service.view(db, ctx[2])
        saved = service.put_item(
            db, ctx[2], body(ctx, expected_revision=cart["revision"])
        )
        review = checkout.prepare(db, ctx[2], command(ctx, saved))
        other = orders.submit(
            db, ctx[2], UUID(review["id"]), orders.Submit(client_id=uuid4())
        )
    aid = begin(ctx, other)
    payment_observe(ctx, evidence(ctx, aid))
    with ctx[0].begin() as db:
        second = db.scalar(
            select(LedgerItem).where(LedgerItem.order_id == UUID(other["id"]))
        )
        second_id = second.id
        second_net = ledger.item_balances(db, second.id)["seller_held"]
        ledger.transfer(
            db,
            ctx[3],
            second.id,
            ledger.ProceedsTransfer(
                operation_id=uuid4(),
                authority_id=str(uuid4()),
                authority_kind="receipt_confirmed",
                source="seller_held",
                target="seller_available",
                amount_minor=second_net,
            ),
        )
    return second_id, second_net


def test_small_payout_does_not_lock_all_orders_and_fragment_limit_rolls_back(
    eligible_scope, monkeypatch
):
    from fastapi import HTTPException
    from verification.test_payouts import quote

    scope = eligible_scope
    _, second_net = second_available(scope)
    scope.now = utcnow()
    before = balances(scope)
    monkeypatch.setattr(settings, "PAYOUT_MAX_ALLOCATION_ITEMS", 1)
    gross = scope.total + second_net
    with pytest.raises(HTTPException, match="") as rejected:
        reserve(
            scope,
            payouts.Request(client_id=uuid4(), amount_minor=gross),
            quote(scope, gross),
        )
    assert "too many proceeds entries" in rejected.value.detail
    assert balances(scope) == before
    calls = []
    original = payouts.lock_items

    def locked(db, item_ids):
        calls.append(list(item_ids))
        return original(db, item_ids)

    monkeypatch.setattr(settings, "PAYOUT_MAX_ALLOCATION_ITEMS", 1000)
    monkeypatch.setattr(payouts, "lock_items", locked)
    result = reserve(scope)
    assert result["amount_minor"] == 10000
    assert len(calls) == 1 and len(calls[0]) == 1
