"""Durable reply/action boundary with synthetic model providers only."""

# ruff: noqa: F811
import asyncio
from datetime import timedelta
from uuid import UUID
import pytest
from sqlalchemy import select, delete, func
from fastapi import HTTPException

from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_dialogue_service import message, Synthetic, seller_offer
from api.infrastructure.jobs.models import (
    OutboxEvent,
    InboxReceipt,
    PersistedDeadline,
    WorkReplayAudit,
    utcnow,
)
from api.infrastructure.jobs.service import consume, promote_deadlines
from api.modules.dialogue import queue, runner, context, budget
from api.modules.dialogue.models import Turn, Invocation
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.adapter import ModelUnavailable
from api.modules.conversations import service as conversations, schemas
from api.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    NegotiationSession,
)
from api.modules.offers.models import Offer, Agreement
from api.modules.pricepal.models import DecisionRecord
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def assistant(chat, monkeypatch):
    monkeypatch.setattr(settings, "PRICEPAL_MODEL_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "PRICEPAL_MODEL_CHAT_ENABLED", True)
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "PRICEPAL_MODEL_API_KEY", SecretStr("synthetic-test-key"))
    yield chat
    with chat[0].begin() as db:
        mids = list(db.scalars(select(Turn.message_id).where(Turn.buyer_id == chat[2])))
        refs = [str(x) for x in mids]
        events = select(OutboxEvent.id).where(
            OutboxEvent.event_type.in_(["dialogue.respond", "dialogue.recover"]),
            OutboxEvent.refs["message_id"].astext.in_(refs),
        )
        db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
        db.execute(delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events)))
        db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
        db.execute(
            delete(PersistedDeadline).where(
                PersistedDeadline.event_type.in_(
                    ["dialogue.respond", "dialogue.recover"]
                ),
                PersistedDeadline.refs["message_id"].astext.in_(refs),
            )
        )
        db.execute(delete(Invocation).where(Invocation.buyer_id == chat[2]))


def event_for(chat, mid, kind="dialogue.respond"):
    with chat[0].begin() as db:
        row = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == kind,
                OutboxEvent.refs["message_id"].astext == str(mid),
            )
        )
        assert row.refs == {"message_id": str(mid)}
        return row.id


def process(chat, mid, model, *, event_id=None, now=None):
    eid = event_id or event_for(chat, mid)
    assert (
        consume(
            chat[0],
            eid,
            {
                "dialogue.respond": queue.accept_event,
                "dialogue.recover": queue.accept_event,
            },
            now=now,
        )
        == "completed"
    )
    return asyncio.run(runner.process_event(chat[0], eid, model=model))


def reply(chat, mid):
    with chat[0].begin() as db:
        turn = db.get(Turn, mid)
        row = (
            db.get(ConversationMessage, turn.response_message_id)
            if turn.response_message_id
            else None
        )
        public = (
            conversations.message_dict(db.get(Conversation, chat[4]), row)
            if row
            else None
        )
        return turn.state, turn.action, public


def test_one_durable_encrypted_attributed_reply_and_offer_per_message(assistant):
    mid = message(assistant)
    model = Synthetic()
    assert process(assistant, mid, model) == "replied"
    assert process(assistant, mid, model) == "replied" and model.calls == 1
    state, action, public = reply(assistant, mid)
    assert public["author"] == "pricepal" and "₦" in public["text"]
    assert "quantity" in public["text"] and action["kind"] == "offer"
    with assistant[0].begin() as db:
        assert (
            public["text"]
            not in db.get(ConversationMessage, UUID(public["id"])).ciphertext
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == assistant[5])
            )
            == 1
        )
        assert db.scalar(select(func.count()).select_from(Agreement)) == 0


def test_unavailable_has_honest_fallback_and_never_retries_provider(assistant):
    class Failure(Synthetic):
        async def interpret(self, context):
            self.calls += 1
            raise ModelUnavailable("timeout")

    mid, model = message(assistant), Failure()
    assert process(assistant, mid, model) == "unavailable"
    assert process(assistant, mid, model) == "unavailable" and model.calls == 1
    assert "No deal has been accepted" in reply(assistant, mid)[2]["text"]


def test_stale_queued_message_is_discarded_without_provider_call(assistant):
    old = message(assistant)
    message(assistant, "Please wait")
    model = Synthetic()
    assert process(assistant, old, model) == "discarded" and model.calls == 0
    assert reply(assistant, old)[2] is None


def test_seller_takeover_during_model_request_suppresses_reply(assistant):
    factory, seller, _, _, _, nid = assistant
    mid = message(assistant)

    def takeover():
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

    assert process(assistant, mid, Synthetic(takeover)) == "discarded"
    assert reply(assistant, mid)[2] is None


def test_change_after_interpretation_before_reply_commit_suppresses_actions(
    assistant, monkeypatch
):
    mid = message(assistant)
    original = runner.commit_reply

    def interleave(factory, message_id, **kwargs):
        message(assistant, "Actually, don’t go ahead yet")
        return original(factory, message_id, **kwargs)

    monkeypatch.setattr(runner, "commit_reply", interleave)
    assert process(assistant, mid, Synthetic()) == "discarded"
    with assistant[0].begin() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(DecisionRecord)
                .where(DecisionRecord.negotiation_id == assistant[5])
            )
            == 0
        )


def test_failure_after_decision_rolls_back_all_business_changes(assistant, monkeypatch):
    mid = message(assistant)
    with assistant[0].begin() as db:
        epoch = db.get(NegotiationSession, assistant[5]).epoch

    def rejected(*args, **kwargs):
        raise HTTPException(409, "Synthetic changed offer authority")

    monkeypatch.setattr(runner.offers, "issue", rejected)
    assert process(assistant, mid, Synthetic()) == "discarded"
    with assistant[0].begin() as db:
        assert db.get(NegotiationSession, assistant[5]).epoch == epoch
        assert (
            db.scalar(
                select(func.count())
                .select_from(DecisionRecord)
                .where(DecisionRecord.negotiation_id == assistant[5])
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == assistant[5])
            )
            == 0
        )


def test_current_seller_offer_is_honored_and_clear_acceptance_creates_no_agreement(
    assistant,
):
    issued = seller_offer(assistant, 75000)
    factory, seller, _, _, _, nid = assistant
    with factory.begin() as db:
        conversations.control(
            db,
            db.get(User, seller),
            nid,
            schemas.Control(
                expected_epoch=db.get(NegotiationSession, nid).epoch, action="resume"
            ),
        )

    class Accept(Synthetic):
        async def interpret(self, context):
            return Interpretation(intent="acceptance_clear", certainty="clear")

    mid = message(assistant, "I’ll take the deal")
    assert process(assistant, mid, Accept()) == "replied"
    assert reply(assistant, mid)[1] == {"kind": "summary", "offer_id": issued["id"]}
    with factory.begin() as db:
        assert db.scalar(select(func.count()).select_from(Agreement)) == 0


def test_crashed_provider_reservation_is_recovered_without_another_call(assistant):
    from types import SimpleNamespace

    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    with factory.begin() as db:
        prepared = context.prepare(db, SimpleNamespace(id=buyer), nid, mid)
        row, _ = budget.reserve(db, prepared, budget.Limits(), timeout_seconds=8)
        row.deadline_at = utcnow() - timedelta(seconds=1)
    future = utcnow() + timedelta(minutes=5)
    assert promote_deadlines(factory, now=future) >= 1
    model = Synthetic()
    assert (
        process(
            assistant,
            mid,
            model,
            event_id=event_for(assistant, mid, "dialogue.recover"),
            now=future,
        )
        == "unavailable"
    )
    assert model.calls == 0 and reply(assistant, mid)[2]["author"] == "pricepal"


def test_http_projects_only_public_assistant_state_and_preserves_participant_scope(
    assistant,
):
    from types import SimpleNamespace
    from uuid import uuid4
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.modules.conversations.http import router
    from api.infrastructure.identity.http import current_user
    from api.v1.database.db import get_db

    factory, _, buyer, _, cid, _ = assistant
    mid = message(assistant)
    principal = SimpleNamespace(id=buyer)
    app = FastAPI()
    app.include_router(router)

    def session():
        with factory() as db:
            yield db

    from api.modules.conversations.guest_http import conversation_user
    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[conversation_user] = app.dependency_overrides[current_user]
    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        before = client.get(f"/api/v1/conversations/{cid}").json()
        assert before["assistant"]["enabled"] is True
        assert before["messages"][-1]["assistant_status"] == "queued"
        process(assistant, mid, Synthetic())
        after = client.get(f"/api/v1/conversations/{cid}")
        assert after.json()["messages"][-1]["author"] == "pricepal"
        assert after.json()["messages"][-1]["assistant_action"]["kind"] == "offer"
        assert "reserved_microusd" not in after.text and "fence" not in after.text
        principal.id = uuid4()
        assert client.get(f"/api/v1/conversations/{cid}").status_code == 404


def test_resume_after_interpretation_committed_reuses_result_without_provider_call(
    assistant,
):
    mid = message(assistant)
    factory, _, buyer, _, _, nid = assistant
    first_model = Synthetic()
    assert (
        asyncio.run(
            runner.interpret_turn(
                factory,
                buyer_id=buyer,
                negotiation_id=nid,
                message_id=mid,
                model=first_model,
            )
        )["status"]
        == "interpreted"
    )
    second_model = Synthetic()
    assert process(assistant, mid, second_model) == "replied"
    assert first_model.calls == 1 and second_model.calls == 0


def test_reply_storage_failure_rolls_back_offer_and_recovers_without_rebilling(
    assistant, monkeypatch
):
    mid, model = message(assistant), Synthetic()
    original = conversations.append

    def broken(*args, **kwargs):
        raise RuntimeError("Synthetic reply write failure")

    monkeypatch.setattr(conversations, "append", broken)
    with pytest.raises(RuntimeError):
        process(assistant, mid, model)
    with assistant[0].begin() as db:
        assert db.get(Turn, mid).state == "queued"
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == assistant[5])
            )
            == 0
        )
    monkeypatch.setattr(conversations, "append", original)
    assert process(assistant, mid, model) == "replied" and model.calls == 1


def test_concurrent_workers_make_one_call_and_one_reply(assistant):
    mid = message(assistant)
    eid = event_for(assistant, mid)
    assert (
        consume(assistant[0], eid, {"dialogue.respond": queue.accept_event})
        == "completed"
    )

    async def exercise():
        started, release = asyncio.Event(), asyncio.Event()

        class Paused(Synthetic):
            async def interpret(self, context):
                self.calls += 1
                started.set()
                await release.wait()
                return Interpretation(intent="ask_price", certainty="clear")

        model = Paused()
        task = asyncio.create_task(runner.process_event(assistant[0], eid, model=model))
        await asyncio.wait_for(started.wait(), 3)
        assert await runner.process_event(assistant[0], eid, model=model) == "pending"
        release.set()
        assert await task == "replied" and model.calls == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("timing", ["queued", "inflight"])
def test_buyer_account_revocation_fences_delayed_assistant_work(assistant, timing):
    mid = message(assistant)

    def revoke():
        with assistant[0].begin() as db:
            db.get(User, assistant[2]).is_active = False

    model = Synthetic(revoke if timing == "inflight" else None)
    if timing == "queued":
        revoke()
    assert process(assistant, mid, model) == "discarded"
    assert model.calls == (1 if timing == "inflight" else 0)
    assert reply(assistant, mid)[2] is None


def test_precheck_does_not_overwrite_reply_completed_after_initial_read(
    assistant, monkeypatch
):
    mid, model = message(assistant), Synthetic()
    original = context.prepare
    interleaved = False

    def interleave(*args, **kwargs):
        nonlocal interleaved
        if not interleaved:
            interleaved = True
            assert (
                runner.commit_reply(assistant[0], mid, status="unavailable")
                == "unavailable"
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(context, "prepare", interleave)
    assert process(assistant, mid, model) == "unavailable"
    assert reply(assistant, mid)[0] == "unavailable" and model.calls == 0


def test_concession_memory_survives_offer_publication_without_rewarding_repetition(
    assistant,
):
    totals = []

    class Bid(Synthetic):
        def __init__(self, quote):
            super().__init__()
            self.quote = quote

        async def interpret(self, context):
            return Interpretation(
                intent="make_offer",
                price_text=self.quote,
                price_basis="selection_total",
                certainty="clear",
            )

    for quote in ("850", "900", "900"):
        mid = message(assistant, f"Can I pay {quote} total?")
        assert process(assistant, mid, Bid(quote)) == "replied"
        action = reply(assistant, mid)[1]
        with assistant[0].begin() as db:
            totals.append(db.get(Offer, UUID(action["offer_id"])).total_minor)
    assert totals[0] > totals[1] and totals[1] == totals[2]


def test_configured_provider_path_uses_real_adapter_budget_and_reported_usage(assistant, monkeypatch):
    import json
    import httpx
    from pydantic import SecretStr
    from api.modules.dialogue.provider import configured_limits

    requests = []
    def transport(request):
        requests.append(request)
        schema = json.loads(request.content)['generationConfig']['responseJsonSchema']
        output = ({'text':'Happy to help! Would {{amount_0}} work for you?'}
                  if 'text' in schema['properties'] else {'intent':'ask_price','certainty':'clear'})
        return httpx.Response(200, json={
            'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(output)}]}}],
            'usageMetadata':{'promptTokenCount':1000,'candidatesTokenCount':40,'thoughtsTokenCount':5},
        })
    monkeypatch.setattr(settings,'PRICEPAL_MODEL_API_KEY',SecretStr('synthetic-only-key'))
    monkeypatch.setattr(settings,'PRICEPAL_MODEL_TIMEOUT_SECONDS',3.5)
    monkeypatch.setattr(runner,'create_model_client',lambda config:httpx.AsyncClient(transport=httpx.MockTransport(transport)))
    assert configured_limits(settings).max_concurrent == 4
    mid = message(assistant, 'How much for this selection?')
    assert process(assistant, mid, None) == 'replied'
    assert reply(assistant, mid)[2]['text'].startswith('Happy to help!')
    assert len(requests) == 2  # interpretation plus independently budgeted writing
    assert requests[0].extensions['timeout']['read'] == 3.5
    with assistant[0].begin() as db:
        call = db.get(Invocation, mid)
        assert call.input_tokens == 1000 and call.thinking_tokens == 5
        assert call.input_rate_microusd == 250_000


def test_product_question_reply_is_sourced_and_creates_no_offer(assistant):
    from api.modules.catalog.models import CatalogProduct
    class ProductAnswer:
        async def interpret(self, public):
            assert public.product_description == 'Made from cotton. Wash by hand.'
            return Interpretation(intent='product_question', evidence_text='Made from cotton.', certainty='clear')
    with assistant[0].begin() as db:
        neg = db.get(NegotiationSession, assistant[5])
        db.get(CatalogProduct, neg.product_id).description = 'Made from cotton. Wash by hand.'
    mid = message(assistant, 'What material is this?')
    assert process(assistant, mid, ProductAnswer()) == 'replied'
    data = reply(assistant, mid)
    assert 'Made from cotton.' in str(data)
    with assistant[0].begin() as db:
        assert db.scalar(select(func.count()).select_from(Offer).where(Offer.negotiation_id == assistant[5])) == 0


def test_missing_key_disables_queue_without_breaking_buyer_messages(assistant, monkeypatch):
    from pydantic import SecretStr
    monkeypatch.setattr(settings, 'PRICEPAL_MODEL_API_KEY', SecretStr(''))
    assert not queue.enabled()
    mid = message(assistant, 'How much is this?')
    with assistant[0].begin() as db:
        assert db.get(ConversationMessage, mid) is not None
        assert db.get(Turn, mid) is None
        assert db.get(Invocation, mid) is None
