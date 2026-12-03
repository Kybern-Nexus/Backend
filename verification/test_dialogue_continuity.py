"""Buyer-reported single-unit and clarification continuity regressions."""

# ruff: noqa: F811
from uuid import uuid4

import pytest

from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.modules.dialogue import context, responses
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.interpretation import propose
from api.modules.dialogue.models import Invocation
from api.v1.app.user.models.user_model import User
from verification.test_dialogue import context as public_context
from verification.test_dialogue_runner import (  # noqa: F401
    assistant,
    catalog,
    chat,
    identity,
    process,
    reply,
    work,
)
from verification.test_dialogue_service import message
from verification.test_marts_expression import Expressive


def test_reported_single_unit_offer_does_not_need_quantity_basis():
    text = "Let me pay 85000"
    proposal = propose(
        text,
        Interpretation(intent="make_offer", price_text="85000", certainty="clear"),
        public_context(quantity="1", latest_buyer_text=text),
    )
    assert (
        proposal.next_step == "evaluate_price" and proposal.bid_total_minor == 8500000
    )
    text = "My best offer is 80k for this item"
    proposal = propose(
        text,
        Interpretation(intent="make_offer", price_text="80k", certainty="clear"),
        public_context(quantity="1.000", latest_buyer_text=text),
    )
    assert proposal.bid_total_minor == 8000000


@pytest.mark.parametrize(
    "basis,expected", [("per_unit", 170000), ("selection_total", 85000)]
)
def test_followup_basis_uses_only_server_grounded_pending_offer(basis, expected):
    public = public_context(
        quantity="2",
        pending_offer_minor=85000,
        latest_buyer_text="it's for just a unit",
    )
    proposal = propose(
        public.latest_buyer_text,
        Interpretation(intent="make_offer", price_basis=basis, certainty="clear"),
        public,
    )
    assert proposal.bid_total_minor == expected
    assert not proposal.creates_agreement
    absent = public.model_copy(update={"pending_offer_minor": None})
    assert (
        propose(
            public.latest_buyer_text,
            Interpretation(intent="make_offer", price_basis=basis, certainty="clear"),
            absent,
        ).clarification
        == "confirm_price"
    )


def test_history_or_invented_amount_cannot_replace_grounded_pending_offer():
    public = public_context(quantity="2", pending_offer_minor=85000)
    proposal = propose(
        "it's per unit",
        Interpretation(
            intent="make_offer",
            price_text="500",
            price_basis="per_unit",
            certainty="clear",
        ),
        public,
    )
    assert proposal.next_step == "clarify" and proposal.bid_total_minor is None
    proposal = propose(
        "okay", Interpretation(intent="acceptance_clear", certainty="clear"), public
    )
    assert proposal.clarification == "confirm_acceptance"


class Clarifier:
    def __init__(self):
        self.contexts = []

    async def interpret(self, public):
        self.contexts.append(public)
        if public.pending_offer_minor is not None:
            return Interpretation(
                intent="make_offer", price_basis="per_unit", certainty="clear"
            )
        return Interpretation(intent="make_offer", price_text="850", certainty="clear")


def multiple_selection(assistant):
    factory, seller, buyer, store, cid, nid = assistant
    with factory.begin() as db:
        previous = db.get(NegotiationSession, nid)
        current = conversations.start(
            db,
            db.get(User, buyer),
            cid,
            schemas.Start(
                product_id=previous.product_id,
                variant_id=previous.variant_id,
                unit_id=previous.unit_id,
                quantity="2",
            ),
        )
        return factory, seller, buyer, store, cid, current.id


@pytest.mark.integration
def test_pending_basis_survives_normal_queue_and_reply_commit(assistant):
    assistant = multiple_selection(assistant)
    factory, _, buyer, _, _, nid = assistant
    model = Clarifier()
    first = message(assistant, "Let me pay 850")
    assert process(assistant, first, model) == "replied"
    assert "price per unit" in reply(assistant, first)[2]["text"]
    second = message(assistant, "it's for just a unit")
    assert process(assistant, second, model) == "replied"
    assert model.contexts[-1].pending_offer_minor == 85000
    with factory.begin() as db:
        result = db.get(Invocation, second).result
        assert result["proposal"]["bid_total_minor"] == 170000
    assert "price per unit" not in reply(assistant, second)[2]["text"]


@pytest.mark.integration
@pytest.mark.parametrize("change", ["seller_message", "catalog"])
def test_intervening_seller_or_catalog_change_clears_pending_price(assistant, change):
    from api.modules.catalog.models import CatalogProduct

    assistant = multiple_selection(assistant)
    factory, seller, buyer, _, cid, nid = assistant
    model = Clarifier()
    assert process(assistant, message(assistant, "Let me pay 850"), model) == "replied"
    with factory.begin() as db:
        if change == "seller_message":
            conversations.post_message(
                db,
                db.get(User, seller),
                cid,
                schemas.MessageCreate(
                    client_id=uuid4(),
                    text="Let us discuss the product first",
                ),
            )
        else:
            product = db.get(CatalogProduct, db.get(NegotiationSession, nid).product_id)
            product.version += 1
    mid = message(assistant, "it's for just a unit")
    with factory.begin() as db:
        assert (
            context.prepare(
                db, db.get(User, buyer), nid, mid
            ).context.pending_offer_minor
            is None
        )


@pytest.mark.integration
def test_writer_never_receives_notice_and_echoes_are_deduplicated(assistant):
    model = Expressive(
        writing="Would {{amount_0}} work for you? "
        + responses.OFFER_NOTICE
        + " "
        + responses.OFFER_NOTICE
    )
    mid = message(assistant)
    assert process(assistant, mid, model) == "replied"
    text = reply(assistant, mid)[2]["text"]
    assert text.count(responses.OFFER_NOTICE) == 1
    assert responses.OFFER_NOTICE not in model.request.authorized_response
    assert model.request.required_amount_slots == ("{{amount_0}}",)


def test_wire_schema_valid_irrelevant_fields_cannot_break_or_authorize_a_turn():
    import json

    from api.modules.dialogue.adapter import parse_output

    text = "No, I really cannot go above 5,000"
    result = parse_output(
        json.dumps(
            {
                "intent": "make_offer",
                "price_text": "5,000",
                "evidence_text": text,
                "price_basis": "selection_total",
                "certainty": "clear",
            }
        )
    )
    assert result.evidence_text is None
    assert propose(text, result, public_context()).bid_total_minor == 500000
    result = parse_output(
        json.dumps(
            {
                "intent": "other",
                "price_text": "5,000",
                "evidence_text": "invented history",
                "certainty": "clear",
            }
        )
    )
    assert result.price_text is None and result.evidence_text is None
    proposal = propose("what do you mean?", result, public_context())
    assert proposal.next_step == "continue" and proposal.bid_total_minor is None
    assert not proposal.creates_agreement


@pytest.mark.parametrize(
    "change",
    [
        {"evidence_text": []},
        {"price_text": {}},
        {"intent": "approve_sale"},
        {"minimum": 5000},
    ],
)
def test_unused_field_normalization_does_not_accept_invalid_types_or_authority(change):
    import json

    from api.modules.dialogue.adapter import ModelUnavailable, parse_output

    with pytest.raises(ModelUnavailable):
        parse_output(json.dumps({"intent": "other", "certainty": "clear", **change}))


@pytest.mark.integration
def test_reported_revised_budget_and_explanation_do_not_create_unavailable_reply(
    assistant,
):
    import json

    from api.modules.dialogue.adapter import parse_output

    class Followup:
        async def interpret(self, public):
            if public.latest_buyer_text == "what do you mean?":
                return parse_output(
                    json.dumps(
                        {
                            "intent": "explanation_question",
                            "price_text": "5,000",
                            "evidence_text": "repeated earlier amount",
                            "certainty": "clear",
                        }
                    )
                )
            amount = "5,000" if "5,000" in public.latest_buyer_text else "6,000"
            return parse_output(
                json.dumps(
                    {
                        "intent": "make_offer",
                        "price_text": amount,
                        "evidence_text": public.latest_buyer_text,
                        "price_basis": "selection_total",
                        "certainty": "clear",
                    }
                )
            )

    from api.modules.catalog.models import CatalogProduct, CatalogVariant

    with assistant[0].begin() as db:
        selection = db.get(NegotiationSession, assistant[5])
        variant = db.get(CatalogVariant, selection.variant_id)
        variant.asking_price_minor = 900000
        variant.private_minimum_minor = 700000
        db.get(CatalogProduct, selection.product_id).name = "Daily Moisture Body Lotion"
    model = Followup()
    for text in (
        "My total offer is ₦6,000 for 1 item of Daily Moisture Body Lotion. Is this acceptible offer",
        "No, I really cannot go above 5,000",
        "what do you mean?",
    ):
        mid = message(assistant, text)
        assert process(assistant, mid, model) == "replied"
        assert "temporarily unable" not in reply(assistant, mid)[2]["text"]


@pytest.mark.integration
def test_explanation_preserves_current_offer_without_new_decision_or_agreement(
    assistant,
):
    from sqlalchemy import func, select

    from api.modules.offers.models import Agreement, Offer
    from verification.test_dialogue_service import Synthetic

    initial = message(assistant)
    assert process(assistant, initial, Synthetic()) == "replied"

    class Explain:
        async def interpret(self, public):
            return Interpretation(intent="explanation_question", certainty="clear")

    mid = message(assistant, "what do you mean?")
    assert process(assistant, mid, Explain()) == "replied"
    text = reply(assistant, mid)[2]["text"]
    assert "current offer" in text and "no deal has been accepted" in text
    with assistant[0].begin() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Offer)
                .where(Offer.negotiation_id == assistant[5])
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Agreement)
                .where(Agreement.negotiation_id == assistant[5])
            )
            == 0
        )
