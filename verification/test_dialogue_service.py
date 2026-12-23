"""Real PostgreSQL authority/activity fencing around synthetic model calls."""

# ruff: noqa: F811
import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import delete
from fastapi import HTTPException

from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from api.modules.conversations import service as conversations, schemas
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.catalog.models import CatalogVariant
from api.modules.dialogue.adapter import Disabled
from api.modules.dialogue.models import Invocation
from api.modules.dialogue.budget import Limits
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.orchestration import interpret_turn
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.modules.offers import service as offers, schemas as offer_schemas

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def clean_invocations(chat):
    yield
    with chat[0].begin() as db:
        db.execute(delete(Invocation).where(Invocation.buyer_id == chat[2]))


def message(chat, text="Can I pay 850 total?"):
    factory, _, buyer, _, cid, nid = chat
    with factory.begin() as db:
        return conversations.post_message(
            db,
            db.get(User, buyer),
            cid,
            schemas.MessageCreate(client_id=uuid4(), text=text, negotiation_id=nid),
        ).id


def invoke(chat, mid, model, **changes):
    factory, _, buyer, _, _, nid = chat
    return asyncio.run(
        interpret_turn(
            factory,
            buyer_id=buyer,
            negotiation_id=nid,
            message_id=mid,
            model=model,
            **changes,
        )
    )


class Synthetic:
    def __init__(self, callback=None):
        self.callback = callback
        self.calls = 0

    async def interpret(self, context):
        self.calls += 1
        self.context = context
        if self.callback:
            self.callback()
        return Interpretation(
            intent="make_offer",
            price_text="850",
            price_basis="selection_total",
            certainty="clear",
        )


def test_projection_holds_no_business_connection_and_has_no_private_fields(chat):
    factory = chat[0]
    with factory.begin() as db:
        db.get(Store, chat[3]).store_name = "Synthetic merchant"
    mid = message(chat)

    def outside():
        assert factory.kw["bind"].pool.checkedout() == 0

    model = Synthetic(outside)
    result = invoke(chat, mid, model)
    assert result["proposal"]["bid_total_minor"] == 85000
    assert not result["creates_agreement"]
    fields = set(model.context.model_dump())
    assert fields == {
        "store_name",
        "product_name",
        "product_description",
        "variant_name",
        "quantity",
        "unit_name",
        "latest_buyer_text",
        "history",
        "current_offer",
        "listed_total_minor",
        "pending_offer_minor",
        "store_fulfilment",
        "available_variants",
        "available_stock",
        "return_policy_summary",
    }
    for internal in chat[1:]:
        assert str(internal) not in model.context.model_dump_json()


@pytest.mark.parametrize("change", ["takeover", "message", "catalog"])
def test_inflight_result_discarded_after_authority_activity_or_catalog_change(
    chat, change
):
    factory, seller, _, _, cid, nid = chat
    mid = message(chat)

    def mutate():
        if change == "message":
            message(chat, "Actually, wait a moment")
        else:
            with factory.begin() as db:
                neg = db.get(NegotiationSession, nid)
                if change == "takeover":
                    conversations.control(
                        db,
                        db.get(User, seller),
                        nid,
                        schemas.Control(expected_epoch=neg.epoch, action="takeover"),
                    )
                else:
                    variant = db.get(CatalogVariant, neg.variant_id)
                    variant.version += 1

    with pytest.raises(HTTPException) as error:
        invoke(chat, mid, Synthetic(mutate))
    assert error.value.status_code == 409


def test_old_message_and_wrong_buyer_never_reach_provider(chat):
    old = message(chat)
    newest = message(chat, "850 total please")
    model = Synthetic()
    with pytest.raises(HTTPException):
        invoke(chat, old, model)
    factory, _, _, _, _, nid = chat
    with pytest.raises(HTTPException):
        asyncio.run(
            interpret_turn(
                factory,
                buyer_id=uuid4(),
                negotiation_id=nid,
                message_id=newest,
                model=model,
            )
        )
    assert model.calls == 0


def test_unavailable_does_not_append_messages_or_change_authority(chat):
    factory, _, _, _, cid, nid = chat
    mid = message(chat)
    with factory.begin() as db:
        version = db.get(Conversation, cid).message_version
        epoch = db.get(NegotiationSession, nid).epoch
    assert invoke(chat, mid, Disabled()) == {
        "status": "unavailable",
        "proposal": None,
        "creates_agreement": False,
    }
    with factory.begin() as db:
        assert db.get(Conversation, cid).message_version == version
        assert db.get(NegotiationSession, nid).epoch == epoch


def seller_offer(chat, amount):
    factory, seller, _, _, _, nid = chat
    with factory.begin() as db:
        return offers.issue(
            db,
            db.get(User, seller),
            nid,
            offer_schemas.Issue(
                client_id=uuid4(),
                expected_epoch=db.get(NegotiationSession, nid).epoch,
                seller_total_minor=amount,
                conditions_confirmed=True,
                conditions="Pickup only",
            ),
        )


def test_current_offer_projection_preserves_seller_terms_without_authority_tokens(chat):
    issued = seller_offer(chat, 75000)
    factory, seller, _, _, _, nid = chat
    with factory.begin() as db:
        conversations.control(
            db,
            db.get(User, seller),
            nid,
            schemas.Control(
                expected_epoch=db.get(NegotiationSession, nid).epoch, action="resume"
            ),
        )
    mid = message(chat)
    model = Synthetic()
    invoke(chat, mid, model)
    public = model.context.current_offer
    assert public.total_minor == 75000 and public.issuer == "seller"
    assert public.conditions == "Pickup only"
    assert issued["id"] not in model.context.model_dump_json()
    assert "fingerprint" not in model.context.model_dump_json()


def test_new_seller_offer_during_inference_invalidates_result(chat):
    mid = message(chat)
    with pytest.raises(HTTPException) as error:
        invoke(chat, mid, Synthetic(lambda: seller_offer(chat, 74000)))
    assert error.value.status_code == 409


def test_duplicate_inflight_message_has_one_provider_call_and_replays(chat):
    factory, _, buyer, _, _, nid = chat
    mid = message(chat)

    async def exercise():
        started, release = asyncio.Event(), asyncio.Event()

        class Paused(Synthetic):
            async def interpret(self, context):
                self.calls += 1
                started.set()
                await release.wait()
                return Interpretation(intent="ask_price", certainty="clear")

        model = Paused()

        async def turn():
            return await interpret_turn(
                factory, buyer_id=buyer, negotiation_id=nid, message_id=mid, model=model
            )

        task = asyncio.create_task(turn())
        await asyncio.wait_for(started.wait(), 3)
        pending = await turn()
        assert pending["status"] == "pending" and model.calls == 1
        release.set()
        first = await task
        assert await turn() == first and model.calls == 1

    asyncio.run(exercise())


def test_budget_rejection_never_reaches_provider(chat):
    mid = message(chat)
    model = Synthetic()
    result = invoke(chat, mid, model, limits=Limits(daily_microusd=1))
    assert result["status"] == "unavailable" and model.calls == 0


def test_per_buyer_limit_is_shared_across_invocations(chat):
    model = Synthetic()
    limits = Limits(buyer_per_minute=1)
    assert invoke(chat, message(chat), model, limits=limits)["status"] == "interpreted"
    assert invoke(chat, message(chat), model, limits=limits)["status"] == "unavailable"
    assert model.calls == 1


def test_failed_provider_request_is_not_retried_and_keeps_budget_reservation(chat):
    from api.modules.dialogue.adapter import ModelUnavailable

    class Failure(Synthetic):
        async def interpret(self, context):
            self.calls += 1
            raise ModelUnavailable("timeout")

    mid = message(chat)
    model = Failure()
    assert invoke(chat, mid, model)["status"] == "unavailable"
    assert invoke(chat, mid, model)["status"] == "unavailable"
    assert model.calls == 1
    with chat[0].begin() as db:
        row = db.get(Invocation, mid)
        assert row.state == "unavailable" and row.reserved_microusd > 0


def test_completed_interpretation_cannot_replay_across_catalog_revision(chat):
    mid = message(chat)
    model = Synthetic()
    assert invoke(chat, mid, model)["status"] == "interpreted"
    with chat[0].begin() as db:
        neg = db.get(NegotiationSession, chat[5])
        db.get(CatalogVariant, neg.variant_id).version += 1
    assert invoke(chat, mid, model)["status"] == "discarded"
    assert model.calls == 1


def test_provider_usage_is_recorded_without_releasing_conservative_reservation(chat):
    from api.modules.dialogue.adapter import Completion, Usage

    class Measured(Synthetic):
        async def interpret(self, context):
            return Completion(
                Interpretation(intent="ask_price", certainty="clear"),
                Usage(1000, 100, 20),
            )

    mid = message(chat)
    assert invoke(chat, mid, Measured())["status"] == "interpreted"
    with chat[0].begin() as db:
        row = db.get(Invocation, mid)
        assert (row.input_tokens, row.output_tokens, row.thinking_tokens) == (
            1000,
            100,
            20,
        )
        assert row.reserved_microusd > 0


def test_last_daily_slot_is_serialized_between_independent_connections(chat):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from api.modules.dialogue import context as preparation, budget
    from api.modules.dialogue.adapter import ModelUnavailable

    factory, _, buyer, _, _, nid = chat
    mid = message(chat)
    with factory.begin() as db:
        prepared = preparation.prepare(db, SimpleNamespace(id=buyer), nid, mid)
    # Synthetic future UTC day avoids sharing quota with unrelated verification.
    now = datetime(2040, 1, 1, tzinfo=timezone.utc)

    def attempt(_):
        try:
            with factory.begin() as db:
                _, admitted = budget.reserve(
                    db,
                    replace(prepared, message_id=uuid4()),
                    Limits(daily_calls=1),
                    timeout_seconds=8,
                    now=now,
                )
            return admitted
        except ModelUnavailable:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [False, True]
