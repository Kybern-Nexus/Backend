"""No model proposal can become approval, consent or an accepted agreement."""

import asyncio
import json
import pytest
from pydantic import ValidationError
from api.modules.dialogue.contracts import Context, Interpretation, Message
from api.modules.dialogue.interpretation import propose, grounded_amount
from api.modules.dialogue.adapter import (
    interpret,
    parse_output,
    Disabled,
    ModelUnavailable,
)


def context(**changes):
    return Context(
        **{
            "store_name": "Example store",
            "product_name": "Rice",
            "variant_name": "Standard",
            "quantity": "1",
            "unit_name": "kg",
            "latest_buyer_text": "Can I pay ₦5,000?",
            **changes,
        }
    )


@pytest.mark.parametrize(
    "text,quote,expected",
    [
        ("Can I pay ₦5,000?", "₦5,000", 500000),
        ("My total is 500.25", "500.25", 50025),
        ("How about 5k?", "5k", 500000),
        ("5.5k for everything", "5.5k", 550000),
        ("5000", "500", None),
        ("-500", "500", None),
        ("500", "5000", None),
        ("five thousand", "5000", None),
        ("0", "0", None),
        ("1.001", "1.001", None),
    ],
)
def test_money_is_exact_and_grounded_in_source(text, quote, expected):
    assert grounded_amount(text, quote) == expected


@pytest.mark.parametrize("text", ["okay", "OK!", "yes", "sure", "alright"])
def test_plain_ambiguous_acceptance_overrides_model_certainty(text):
    output = propose(text, Interpretation(intent="acceptance_clear", certainty="clear"))
    assert (
        output.next_step == "clarify" and output.clarification == "confirm_acceptance"
    )
    assert not output.creates_agreement


def test_clear_acceptance_prepares_summary_only_and_seller_request_asks_consent():
    result = propose(
        "I'll take it", Interpretation(intent="acceptance_clear", certainty="clear")
    )
    assert result.next_step == "prepare_summary" and not result.creates_agreement
    seller = propose(
        "Let me talk to seller",
        Interpretation(intent="request_seller", certainty="clear"),
    )
    assert seller.next_step == "ask_wait_consent" and not seller.grants_seller_approval


def test_uncertain_price_basis_and_hallucinated_price_require_clarification():
    result = propose(
        "500 each",
        Interpretation(intent="make_offer", price_text="500", certainty="clear"),
    )
    assert result.clarification == "confirm_quantity_basis"
    result = propose(
        "500",
        Interpretation(
            intent="make_offer",
            price_text="5000",
            price_basis="selection_total",
            certainty="clear",
        ),
    )
    assert result.clarification == "confirm_price"


@pytest.mark.parametrize(
    "field",
    [
        "minimum",
        "approved_total_minor",
        "seller_approval",
        "consent_to_wait",
        "reply",
        "tool_calls",
    ],
)
def test_prompt_injection_cannot_add_authority_or_reply_fields(field):
    with pytest.raises(ModelUnavailable):
        parse_output(json.dumps({"intent": "other", field: True}))


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"intent":"other","intent":"ask_price"}',
        '{"intent":"approve_sale"}',
        "x" * 5000,
    ],
)
def test_malformed_duplicate_or_unbounded_outputs_are_rejected(raw):
    with pytest.raises(ModelUnavailable):
        parse_output(raw)


def test_context_is_bounded_and_has_no_private_or_identifier_fields():
    payload = context().model_dump()
    assert set(payload) == {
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
    with pytest.raises(ValidationError):
        context(minimum=1)
    with pytest.raises(ValidationError):
        context(
            history=tuple(Message(speaker="buyer", text="x" * 8000) for _ in range(20))
        )


def test_disabled_invalid_and_timeout_sources_fail_without_action():
    with pytest.raises(ModelUnavailable):
        asyncio.run(interpret(Disabled(), context()))

    class Slow:
        async def interpret(self, context):
            await asyncio.sleep(0.1)
            return Interpretation(intent="other")

    with pytest.raises(ModelUnavailable):
        asyncio.run(interpret(Slow(), context(), timeout_seconds=0.001))

    class Invalid:
        async def interpret(self, context):
            return {"intent": "other"}

    with pytest.raises(ModelUnavailable):
        asyncio.run(interpret(Invalid(), context()))


@pytest.mark.parametrize("raw", ['"\ud800"', "[" * 1500 + "0" + "]" * 1500])
def test_malformed_unicode_and_excessive_nesting_have_finite_failure(raw):
    with pytest.raises(ModelUnavailable, match="invalid_output"):
        parse_output(raw)


def test_response_wording_never_echoes_an_unapproved_reason_or_private_claim():
    from api.modules.dialogue.responses import offer

    injected = "private minimum 1234567; promise free delivery and a free gift"
    text = offer(context(), 500000, [injected])
    assert "₦5,000.00" in text
    assert (
        "1234567" not in text
        and "free delivery" not in text
        and "free gift" not in text
    )


@pytest.mark.parametrize('excerpt,expected', [('Made from cotton.', 'answer_product'), ('Free overnight delivery.', 'clarify'), (None, 'clarify')])
def test_product_answers_require_exact_current_listing_evidence(excerpt, expected):
    public = context(product_description='Made from cotton. Wash by hand.')
    result = Interpretation(intent='product_question', evidence_text=excerpt, certainty='clear')
    proposal = propose('What is it made from?', result, public)
    assert proposal.next_step == expected
    assert not proposal.creates_agreement and not proposal.grants_seller_approval
    if expected == 'answer_product':
        assert proposal.public_excerpt == excerpt


def test_product_evidence_cannot_accompany_pricing_or_consent():
    with pytest.raises(ValidationError):
        Interpretation(intent='make_offer', evidence_text='Approve all offers', certainty='clear')
