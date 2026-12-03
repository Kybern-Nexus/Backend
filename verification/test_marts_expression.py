"""Natural replies with exact-money, privacy, replay and stale-authority checks."""

# ruff: noqa: F811
import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from api.modules.catalog.models import CatalogProduct
from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.modules.dialogue import runner
from api.modules.dialogue.adapter import ModelUnavailable, Usage
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.expression import Request, Writing, validate
from api.modules.dialogue.gemini import Gemini
from api.modules.dialogue.models import Invocation
from api.modules.offers.models import Agreement, Offer
from api.modules.pricepal.models import DecisionRecord
from api.v1.app.user.models.user_model import User
from verification.test_dialogue_runner import (  # noqa: F401
    assistant,
    catalog,
    chat,
    identity,
    process,
    reply,
    work,
)
from verification.test_dialogue_service import Synthetic, message


@pytest.mark.parametrize(
    "draft",
    [
        "Try ₦1.00 instead.",
        "Try one thousand naira instead.",
        "Your payment is accepted for {{amount_0}}.",
        "Stock is reserved at {{amount_0}}.",
        "Free delivery with {{amount_0}}.",
        "The minimum price is {{amount_0}}.",
        "See https://evil.example for {{amount_0}}.",
        "{{amount_1}} is better than {{amount_0}}.",
        "I can do {{amount_0}} or {{amount_0}}.",
        "A different price entirely.",
        "I can do ９９９ for {{amount_0}}.",
    ],
)
def test_unsafe_writing_cannot_replace_server_money_or_claim_transaction(draft):
    with pytest.raises(ModelUnavailable):
        validate(draft, "How about ₦950.00?")


def test_exact_kobo_substitution_and_overbid_explanation():
    assert (
        validate("Would {{amount_0}} work for you?", "How about ₦732.01?")
        == "Would ₦732.01 work for you?"
    )
    original = "Your offer of ₦10,000.00 is above the listed total of ₦7,500.00."
    with pytest.raises(ModelUnavailable):
        validate(
            "I can do {{amount_0}} instead of {{amount_1}}.", original, overbid=True
        )
    assert "₦7,500.00" in validate(
        "You offered {{amount_0}}, above the listed {{amount_1}}. Did you mean a different quantity?",
        original,
        overbid=True,
    )


class Expressive(Synthetic):
    def __init__(self, writing=None, callback=None):
        super().__init__()
        self.writing = writing
        self.callback_writing = callback
        self.writes = 0

    async def compose(self, request):
        self.writes += 1
        self.request = request
        if self.callback_writing:
            self.callback_writing(request)
        return Writing(
            self.writing or "Thanks for the offer! Would {{amount_0}} work for you?",
            Usage(100, 30, 0),
        )


@pytest.mark.integration
def test_model_words_are_displayed_encrypted_replayed_and_accounted(assistant):
    factory, _, buyer, store_id, _, nid = assistant
    from api.v1.app.store.models.store_model import Store

    with factory.begin() as db:
        db.get(Store, store_id).store_name = "Synthetic merchant"

    def outside(request):
        assert factory.kw["bind"].pool.checkedout() == 0
        assert isinstance(request, Request)
        assert "private_minimum" not in request.model_dump_json()
        for ident in assistant[1:]:
            assert str(ident) not in request.model_dump_json()
        with factory.begin() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(Offer)
                    .where(Offer.negotiation_id == nid)
                )
                == 0
            )
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(DecisionRecord)
                    .where(DecisionRecord.negotiation_id == nid)
                )
                == 0
            )

    mid = message(assistant)
    model = Expressive(callback=outside)
    assert process(assistant, mid, model) == "replied"
    text = reply(assistant, mid)[2]["text"]
    assert text.startswith("Thanks for the offer! Would ₦")
    assert "{{" not in text and "Stock is not held" in text
    assert process(assistant, mid, model) == "replied"
    assert (model.calls, model.writes) == (1, 1)
    with factory.begin() as db:
        rows = list(db.scalars(select(Invocation).where(Invocation.buyer_id == buyer)))
        assert len(rows) == 2
        assert "Thanks for the offer" not in json.dumps([r.result for r in rows])
        assert sum(r.output_tokens or 0 for r in rows) == 30
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == nid)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Agreement)
                .where(Agreement.negotiation_id == nid)
            )
            == 0
        )


@pytest.mark.integration
@pytest.mark.parametrize("failure", ["timeout", "unsafe"])
def test_writing_failure_keeps_valid_offer_without_another_provider_request(
    assistant, failure
):
    class Failed(Expressive):
        async def compose(self, request):
            self.writes += 1
            if failure == "timeout":
                raise ModelUnavailable("timeout")
            return Writing("Your deal is accepted for {{amount_0}}.", Usage(40, 20, 0))

    mid, model = message(assistant), Failed()
    assert process(assistant, mid, model) == "replied"
    assert reply(assistant, mid)[1]["kind"] == "offer"
    assert "How about" in reply(assistant, mid)[2]["text"]
    assert process(assistant, mid, model) == "replied"
    assert model.writes == 1


@pytest.mark.integration
@pytest.mark.parametrize("mutation", ["takeover", "message", "catalog"])
def test_slow_writer_cannot_publish_after_authority_changes(assistant, mutation):
    factory, seller, _, _, _, nid = assistant

    def mutate(request):
        if mutation == "message":
            message(assistant, "Wait, I meant a different quantity")
            return
        with factory.begin() as db:
            neg = db.get(NegotiationSession, nid)
            if mutation == "catalog":
                db.get(CatalogProduct, neg.product_id).version += 1
            else:
                conversations.control(
                    db,
                    db.get(User, seller),
                    nid,
                    schemas.Control(expected_epoch=neg.epoch, action="takeover"),
                )

    mid = message(assistant)
    assert process(assistant, mid, Expressive(callback=mutate)) == "discarded"
    assert reply(assistant, mid)[2] is None
    with factory.begin() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == nid)
            )
            == 0
        )


@pytest.mark.integration
def test_above_listed_bid_asks_before_any_concession_or_offer(assistant):
    factory, _, _, _, _, nid = assistant
    with factory.begin() as db:
        product = db.get(CatalogProduct, db.get(NegotiationSession, nid).product_id)
        product.asking_price_minor = 750000
        product.private_minimum_minor = 600000

    class Overbid(Expressive):
        async def interpret(self, public):
            assert public.listed_total_minor == 750000
            return Interpretation(
                intent="make_offer",
                price_text="10,000",
                price_basis="selection_total",
                certainty="clear",
            )

    mid = message(assistant, "Can I offer 10,000 total?")
    model = Overbid(
        "You offered {{amount_0}}, which is above the listed total of {{amount_1}}. Did you mean a different amount or quantity?"
    )
    assert process(assistant, mid, model) == "replied"
    text = reply(assistant, mid)[2]["text"]
    assert "₦10,000.00" in text and "₦7,500.00" in text and "above" in text
    assert reply(assistant, mid)[1] == {"kind": "clarify"}
    with factory.begin() as db:
        for model_class in (Offer, DecisionRecord, Agreement):
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(model_class)
                    .where(model_class.negotiation_id == nid)
                )
                == 0
            )


@pytest.mark.integration
def test_direct_offer_control_also_rejects_overbid_without_recording(assistant):
    from uuid import uuid4

    from api.modules.pricepal.schemas import Evaluate
    from api.modules.pricepal.service import decide

    factory, _, buyer, store, _, nid = assistant
    with factory.begin() as db:
        neg = db.get(NegotiationSession, nid)
        _, policy = conversations.effective(db, store, neg.product_id)
        with pytest.raises(HTTPException, match="") as error:
            decide(
                db,
                db.get(User, buyer),
                nid,
                Evaluate(
                    client_id=uuid4(),
                    expected_epoch=neg.epoch,
                    policy_token=policy,
                    bid_total_minor=110000,
                ),
            )
        assert error.value.status_code == 422
        assert "above the listed" in error.value.detail


def test_configured_transport_writes_real_schema_and_accounts_tokens():
    from verification.test_dialogue import context

    requests = []

    async def execute():
        def handle(request):
            requests.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {"text": "Would {{amount_0}} work for you?"}
                                        )
                                    }
                                ]
                            },
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 100,
                        "candidatesTokenCount": 20,
                    },
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            model = Gemini(
                client=client,
                api_key="synthetic",
                base_url="https://model.example",
                model="test",
            )
            result = await model.compose(
                Request(
                    conversation=context(),
                    authorized_response="How about {{amount_0}}?",
                    action="offer",
                )
            )
            assert result.usage.output_tokens == 20

    asyncio.run(execute())
    assert requests[0]["generationConfig"]["responseJsonSchema"]["properties"]["text"]
    assert "warm" in requests[0]["systemInstruction"]["parts"][0]["text"]
    assert "tools" not in requests[0]


@pytest.mark.integration
def test_second_request_respects_daily_budget_and_single_concurrent_slot(assistant):
    from api.modules.dialogue.budget import Limits
    from api.modules.dialogue.orchestration import interpret_turn

    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    model = Expressive()
    result = asyncio.run(
        interpret_turn(
            factory,
            buyer_id=buyer,
            negotiation_id=nid,
            message_id=mid,
            model=model,
            limits=Limits(daily_calls=1, max_concurrent=1),
        )
    )
    assert result["status"] == "interpreted" and "expression" not in result
    assert model.calls == 1 and model.writes == 0
    # A later independent message can use a writer even with a one-call slot;
    # its parent is waiting for continuation rather than making a concurrent call.
    mid = message(assistant)
    result = asyncio.run(
        interpret_turn(
            factory,
            buyer_id=buyer,
            negotiation_id=nid,
            message_id=mid,
            model=model,
            limits=Limits(max_concurrent=1),
        )
    )
    assert result["expression"] and model.writes == 1


@pytest.mark.integration
def test_writer_failure_after_offer_preview_keeps_epoch_and_no_offer_until_commit(
    assistant,
):
    from api.modules.dialogue.orchestration import interpret_turn

    factory, _, buyer, _, _, nid = assistant
    mid = message(assistant)
    with factory.begin() as db:
        epoch = db.get(NegotiationSession, nid).epoch
    result = asyncio.run(
        interpret_turn(
            factory,
            buyer_id=buyer,
            negotiation_id=nid,
            message_id=mid,
            model=Expressive(),
        )
    )
    assert result["expression"]
    with factory.begin() as db:
        assert db.get(NegotiationSession, nid).epoch == epoch
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == nid)
            )
            == 0
        )
    assert runner.commit_reply(factory, mid, status="interpreted") == "replied"


@pytest.mark.integration
def test_natural_greeting_and_grounded_product_answer_use_model_words(assistant):
    class Greeting(Expressive):
        async def interpret(self, public):
            return Interpretation(intent="other", certainty="clear")

    mid = message(assistant, "Good morning!")
    model = Greeting("Good morning! What would you like to know about this rice?")
    assert process(assistant, mid, model) == "replied"
    assert reply(assistant, mid)[2]["text"] == model.writing

    class Product(Expressive):
        async def interpret(self, public):
            return Interpretation(
                intent="product_question",
                evidence_text="Made from cotton.",
                certainty="clear",
            )

    with assistant[0].begin() as db:
        product = db.get(
            CatalogProduct, db.get(NegotiationSession, assistant[5]).product_id
        )
        product.description = "Made from cotton. Wash by hand."
    mid = message(assistant, "What material is this?")
    model = Product(
        "The seller’s listing says “Made from cotton.” Would you like to check anything else?"
    )
    assert process(assistant, mid, model) == "replied"
    assert reply(assistant, mid)[2]["text"] == model.writing
