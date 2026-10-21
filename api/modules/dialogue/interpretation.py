"""Treat model extraction as untrusted; ground exact amounts in buyer text."""

import re

from api.modules.catalog.precision import MAX_MONEY

from .contracts import Interpretation, Proposal

_AMBIGUOUS = {"ok", "okay", "yes", "sure", "fine", "alright", "cool", "nice"}
_AMOUNT = re.compile(
    r"(?:(?:₦|NGN|N|#)\s*)?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+))(?:\.([0-9]{1,2}))?([kK])?",
    re.IGNORECASE,
)


def grounded_amount(text, quote):
    if not quote:
        return None
    match = _AMOUNT.fullmatch(quote.strip())
    if not match:
        return None
    # Exact quoted occurrence, with token boundaries: 500 is not evidence for 5000.
    if not re.search(r"(?<![\w.,+-])" + re.escape(quote) + r"(?![\w.,])", text):
        return None
    value = int(match[1].replace(",", "")) * 100 + int((match[2] or "").ljust(2, "0"))
    if match[3]:
        value *= 1000
    return value if 0 < value <= MAX_MONEY else None


def propose(text, result: Interpretation, context=None):
    normalized = text.strip().lower().rstrip(".! ")
    if normalized in _AMBIGUOUS:
        return Proposal(next_step="clarify", clarification="confirm_acceptance")
    if result.certainty != "clear":
        return Proposal(next_step="clarify", clarification="describe_request")
    if result.intent == "make_offer":
        if result.price_basis != "selection_total":
            return Proposal(next_step="clarify", clarification="confirm_quantity_basis")
        amount = grounded_amount(text, result.price_text)
        if amount is None:
            return Proposal(next_step="clarify", clarification="confirm_price")
        return Proposal(next_step="evaluate_price", bid_total_minor=amount)
    if result.intent == "product_question":
        excerpt = result.evidence_text
        if context and excerpt and excerpt in context.product_description:
            return Proposal(next_step="answer_product", public_excerpt=excerpt)
        return Proposal(next_step="clarify", clarification="describe_request")
    if result.intent == "ask_price":
        return Proposal(next_step="evaluate_price")
    if result.intent == "acceptance_clear":
        return Proposal(next_step="prepare_summary")
    if result.intent == "acceptance_ambiguous":
        return Proposal(next_step="clarify", clarification="confirm_acceptance")
    if result.intent == "request_seller":
        return Proposal(next_step="ask_wait_consent")
    return Proposal(next_step="continue")
