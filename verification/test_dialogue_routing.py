"""Real DB fencing and cost reservations for synthetic cross-provider failover."""

# ruff: noqa: F811
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.jobs.service import consume
from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.modules.dialogue import budget, context, queue, routing, runner
from api.modules.dialogue.adapter import Completion, ModelUnavailable, Usage
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.expression import Writing
from api.modules.dialogue.models import Invocation, RouteRun
from api.modules.offers.models import Agreement, Offer
from api.v1.app.user.models.user_model import User
from verification.test_dialogue_runner import (  # noqa: F401
    assistant,
    catalog,
    chat,
    event_for,
    identity,
    process,
    reply,
    work,
)
from verification.test_dialogue_service import Synthetic, message

pytestmark = pytest.mark.integration


class Model:
    def __init__(self, provider, *, fail=False, writing_fail=False, callback=None):
        self.model_name = "test-" + provider
        self.max_output_tokens = 512
        self.provider, self.fail, self.writing_fail, self.callback = (
            provider,
            fail,
            writing_fail,
            callback,
        )
        self.calls = self.writes = 0

    async def interpret(self, public):
        self.calls += 1
        if self.callback:
            self.callback()
        if self.fail:
            raise ModelUnavailable("provider_unavailable", http_status=503)
        return Completion(
            Interpretation(
                intent="make_offer",
                price_text="850",
                price_basis="selection_total",
                certainty="clear",
            ),
            Usage(100, 20, 5),
        )

    async def compose(self, public):
        self.writes += 1
        if self.writing_fail:
            raise ModelUnavailable("provider_unavailable", http_status=503)
        return Writing(
            "Thanks for your offer! Would {{amount_0}} work for you?", Usage(150, 30, 5)
        )


def route(primary=None, secondary=None, **limits):
    primary = primary or Model("gemini")
    secondary = secondary or Model("groq")
    return (
        routing.Routing(
            tuple(
                routing.Candidate(
                    model,
                    budget.Limits(
                        provider=model.provider, model=model.model_name, **limits
                    ),
                )
                for model in (primary, secondary)
            )
        ),
        primary,
        secondary,
    )


def counts(factory, nid):
    with factory.begin() as db:
        return db.scalar(
            select(func.count()).select_from(Offer).where(Offer.negotiation_id == nid)
        )


def test_primary_503_fails_over_once_and_keeps_writing_on_healthy_provider(assistant):
    selected, primary, secondary = route(Model("gemini", fail=True))
    mid = message(assistant)
    assert process(assistant, mid, selected) == "replied"
    assert (primary.calls, primary.writes, secondary.calls, secondary.writes) == (
        1,
        0,
        1,
        1,
    )
    assert reply(assistant, mid)[2]["text"].startswith("Thanks for your offer!")
    assert counts(assistant[0], assistant[5]) == 1
    assert process(assistant, mid, selected) == "replied"
    assert primary.calls == secondary.calls == 1
    with assistant[0].begin() as db:
        rows = list(
            db.scalars(select(Invocation).where(Invocation.buyer_id == assistant[2]))
        )
        assert len(rows) == 3 and sum(r.state == "unavailable" for r in rows) == 1
        root = db.get(RouteRun, mid)
        assert root.state == "interpreted"
        assert "Thanks for your offer!" not in str(root.result)
        assert (
            db.scalar(
                select(func.count())
                .select_from(Agreement)
                .where(Agreement.negotiation_id == assistant[5])
            )
            == 0
        )


def test_writing_failure_falls_over_without_reinterpreting_or_reissuing(assistant):
    selected, primary, secondary = route(Model("gemini", writing_fail=True))
    mid = message(assistant)
    assert process(assistant, mid, selected) == "replied"
    assert (primary.calls, primary.writes, secondary.calls, secondary.writes) == (
        1,
        1,
        0,
        1,
    )
    assert counts(assistant[0], assistant[5]) == 1


def test_primary_circuit_does_not_block_secondary(assistant):
    selected, primary, secondary = route(Model("gemini", fail=True), failure_limit=1)
    assert process(assistant, message(assistant), selected) == "replied"
    assert process(assistant, message(assistant), selected) == "replied"
    assert primary.calls == 1 and secondary.calls == secondary.writes == 2


def test_shared_daily_cap_cannot_be_bypassed_by_fallback(assistant):
    selected, primary, secondary = route(Model("gemini", fail=True), daily_calls=1)
    mid = message(assistant)
    assert process(assistant, mid, selected) == "unavailable"
    assert primary.calls == 1 and secondary.calls == 0
    with assistant[0].begin() as db:
        assert db.get(RouteRun, mid).result["failure_reason"] == "daily_call_limit"


def test_both_providers_failing_does_not_create_offer_or_rebill_on_replay(assistant):
    selected, primary, secondary = route(
        Model("gemini", fail=True), Model("groq", fail=True)
    )
    mid = message(assistant)
    assert process(assistant, mid, selected) == "unavailable"
    assert process(assistant, mid, selected) == "unavailable"
    assert primary.calls == secondary.calls == 1
    assert counts(assistant[0], assistant[5]) == 0


def test_single_concurrency_slot_allows_sequential_failover(assistant):
    selected, _, _ = route(Model("gemini", fail=True), max_concurrent=1)
    assert process(assistant, message(assistant), selected) == "replied"


def test_seller_takeover_during_fallback_discards_every_business_action(assistant):
    factory, seller, _, _, _, nid = assistant

    def takeover():
        assert factory.kw["bind"].pool.checkedout() == 0
        with factory.begin() as db:
            conversations.control(
                db,
                db.get(User, seller),
                nid,
                schemas.Control(
                    expected_epoch=db.get(NegotiationSession, nid).epoch,
                    action="takeover",
                ),
            )

    selected, _, secondary = route(
        Model("gemini", fail=True), Model("groq", callback=takeover)
    )
    mid = message(assistant)
    assert process(assistant, mid, selected) == "discarded"
    assert secondary.writes == 0 and counts(factory, nid) == 0


def test_expired_root_is_not_a_license_to_retry_provider_calls(assistant):
    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    with factory.begin() as db:
        prepared = context.prepare(db, SimpleNamespace(id=buyer), nid, mid)
        routing.claim(db, prepared, 30)
        db.get(RouteRun, mid).deadline_at = utcnow() - timedelta(seconds=1)
    selected, primary, secondary = route()
    assert process(assistant, mid, selected) == "unavailable"
    assert primary.calls == secondary.calls == 0


def test_legacy_result_is_reused_after_enabling_failover(assistant):
    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    original = Synthetic()
    assert (
        asyncio.run(
            runner.interpret_turn(
                factory,
                buyer_id=buyer,
                negotiation_id=nid,
                message_id=mid,
                model=original,
            )
        )["status"]
        == "interpreted"
    )
    selected, primary, secondary = route()
    assert process(assistant, mid, selected) == "replied"
    assert primary.calls == secondary.calls == 0


def test_route_result_survives_removing_fallback_configuration(assistant):
    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    selected, primary, secondary = route()
    assert (
        asyncio.run(
            runner.interpret_turn(
                factory,
                buyer_id=buyer,
                negotiation_id=nid,
                message_id=mid,
                model=selected,
            )
        )["status"]
        == "interpreted"
    )
    legacy = Synthetic()
    assert process(assistant, mid, legacy) == "replied" and legacy.calls == 0


def test_budget_and_report_count_attempts_not_coordination_rows(assistant):
    from api.modules.dialogue.usage import snapshot

    selected, _, _ = route(Model("gemini", fail=True))
    assert process(assistant, message(assistant), selected) == "replied"
    with assistant[0].begin() as db:
        records = list(
            db.scalars(select(Invocation).where(Invocation.buyer_id == assistant[2]))
        )
        assert len(records) == 3
        report = snapshot(db, budget.Limits())
        assert report["calls"] >= 3
        assert {r["provider"] for r in report["providers"]} >= {"gemini", "groq"}


def test_concurrent_delivery_joins_existing_turn_without_rebilling(assistant):
    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    started, proceed = asyncio.Event(), asyncio.Event()

    class Waiting(Model):
        async def interpret(self, public):
            started.set()
            await proceed.wait()
            return await super().interpret(public)

    selected, primary, secondary = route(Waiting("gemini"))

    async def run():
        async def invoke():
            return await runner.interpret_turn(
                factory,
                buyer_id=buyer,
                negotiation_id=nid,
                message_id=mid,
                model=selected,
            )

        first = asyncio.create_task(invoke())
        await started.wait()
        joined = await invoke()
        assert joined["status"] == "pending"
        proceed.set()
        assert (await first)["status"] == "interpreted"

    asyncio.run(run())
    assert primary.calls == primary.writes == 1 and secondary.calls == 0
    assert process(assistant, mid, selected) == "replied"
    assert counts(factory, nid) == 1


def test_disabled_switch_does_not_replay_a_prepared_route(assistant):
    from api.modules.dialogue.adapter import Disabled

    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    selected, _, _ = route()

    async def invoke(model):
        return await runner.interpret_turn(
            factory, buyer_id=buyer, negotiation_id=nid, message_id=mid, model=model
        )

    assert asyncio.run(invoke(selected))["status"] == "interpreted"
    assert asyncio.run(invoke(Disabled()))["status"] == "unavailable"
    assert counts(factory, nid) == 0


def test_route_rejects_different_shared_admission_limits():
    primary, secondary = Model("gemini"), Model("groq")
    with pytest.raises(ValueError, match="share admission caps"):
        routing.Routing(
            (
                routing.Candidate(
                    primary, budget.Limits(provider="gemini", model=primary.model_name)
                ),
                routing.Candidate(
                    secondary,
                    budget.Limits(
                        provider="groq", model=secondary.model_name, daily_calls=200
                    ),
                ),
            )
        )


def test_total_deadline_stops_fallback_after_slow_primary(assistant):
    class Slow(Model):
        async def interpret(self, public):
            self.calls += 1
            await asyncio.sleep(2)

    selected, primary, secondary = route(Slow("gemini"))
    selected = routing.Routing(selected.candidates, timeout_seconds=1)
    assert process(assistant, message(assistant), selected) == "unavailable"
    assert primary.calls == 1 and secondary.calls == 0


def test_unsafe_writing_from_both_providers_keeps_authorized_backend_price(assistant):
    class Unsafe(Model):
        async def compose(self, public):
            self.writes += 1
            return Writing("I accepted your deal for ₦1. Pay now.", Usage(100, 20, 0))

    selected, primary, secondary = route(Unsafe("gemini"), Unsafe("groq"))
    mid = message(assistant)
    assert process(assistant, mid, selected) == "replied"
    assert primary.writes == secondary.writes == 1
    assert "₦1." not in reply(assistant, mid)[2]["text"]
    assert counts(assistant[0], assistant[5]) == 1


def test_route_retention_redacts_encrypted_result_without_rebilling(assistant):
    from api.modules.dialogue.usage import prune_results

    selected, primary, secondary = route()
    mid = message(assistant)
    assert process(assistant, mid, selected) == "replied"
    with assistant[0].begin() as db:
        db.get(RouteRun, mid).created_at = utcnow() - timedelta(days=100)
        assert prune_results(db) >= 1
    with assistant[0].begin() as db:
        assert db.get(RouteRun, mid).result is None
    assert process(assistant, mid, selected) == "replied"
    assert primary.calls == primary.writes == 1 and secondary.calls == 0


def test_migration_refuses_to_drop_populated_coordination_evidence(assistant):
    import importlib

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import InternalError

    selected, _, _ = route()
    assert process(assistant, message(assistant), selected) == "replied"
    migration = importlib.import_module(
        "api.v1.database.migrations.versions.p02f20261203_model_routes"
    )
    with pytest.raises(InternalError, match="Archive Marts routing records"):
        with assistant[0].begin() as db:
            with Operations.context(MigrationContext.configure(db.connection())):
                migration.downgrade()


def test_configured_real_transports_failover_through_reply_commit(assistant):
    import json

    import httpx
    from pydantic import SecretStr

    from api.modules.dialogue.provider import configured_adapter
    from api.v1.utils.config import settings

    async def run():
        requests = []

        def respond(request):
            requests.append(request)
            if request.url.host == "gemini.example":
                return httpx.Response(503, json={"error": "private-provider-body"})
            body = json.loads(request.content)
            public = json.loads(body["messages"][1]["content"])
            if "authorized_response" in public:
                text = {
                    "text": "Thanks for your offer! Would {{amount_0}} work for you?"
                }
            else:
                text = {
                    "intent": "make_offer",
                    "price_text": "850",
                    "evidence_text": None,
                    "price_basis": "selection_total",
                    "certainty": "clear",
                }
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(text)},
                        }
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 40},
                },
            )

        configured = settings.model_copy(
            update={
                "PRICEPAL_MODEL_PROVIDER": "gemini",
                "PRICEPAL_MODEL_FALLBACK_PROVIDER": "groq",
                "PRICEPAL_MODEL_BASE_URL": "https://gemini.example/v1beta",
                "PRICEPAL_MODEL_GROQ_BASE_URL": "https://groq.example/openai/v1",
                "PRICEPAL_MODEL_API_KEY": SecretStr("synthetic-gemini-key"),
                "PRICEPAL_MODEL_GROQ_API_KEY": SecretStr("synthetic-groq-key"),
            }
        )
        mid = message(assistant)
        event_id = event_for(assistant, mid)
        assert (
            consume(assistant[0], event_id, {"dialogue.respond": queue.accept_event})
            == "completed"
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            selected = configured_adapter(configured, client)
            assert (
                await runner.process_event(assistant[0], event_id, model=selected)
                == "replied"
            )
        assert [r.url.host for r in requests] == [
            "gemini.example",
            "groq.example",
            "groq.example",
        ]
        assert requests[1].headers["authorization"] == "Bearer synthetic-groq-key"
        assert requests[0].headers["x-goog-api-key"] == "synthetic-gemini-key"
        assert "Thanks for your offer!" in reply(assistant, mid)[2]["text"]
        assert counts(assistant[0], assistant[5]) == 1

    asyncio.run(run())


def test_failover_log_does_not_name_an_already_failed_provider(assistant, monkeypatch):
    logged = []
    monkeypatch.setattr(
        routing, "diagnostic", lambda event, **fields: logged.append((event, fields))
    )
    selected, primary, secondary = route(
        Model("gemini", fail=True), Model("groq", writing_fail=True)
    )
    assert process(assistant, message(assistant), selected) == "replied"
    assert [
        (fields["source_provider"], fields["target_provider"])
        for event, fields in logged
    ] == [("gemini", "groq")]
    assert primary.calls == 1 and primary.writes == 0 and secondary.writes == 1
