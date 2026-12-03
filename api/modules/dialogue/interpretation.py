"""Treat model extraction as untrusted; ground exact amounts in buyer text."""

import re
from decimal import Decimal, InvalidOperation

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
        amount = grounded_amount(text, result.price_text)
        if amount is None and result.price_text is None and context:
            amount = context.pending_offer_minor
        if amount is None:
            return Proposal(next_step="clarify", clarification="confirm_price")
        try:
            quantity = Decimal(context.quantity) if context else None
        except InvalidOperation:
            quantity = None
        if quantity is not None and (not quantity.is_finite() or quantity <= 0):
            quantity = None
        if result.price_basis == "uncertain" and quantity != 1:
            return Proposal(
                next_step="clarify",
                clarification="confirm_quantity_basis",
                pending_offer_minor=amount,
            )
        if result.price_basis == "per_unit":
            if quantity is None:
                return Proposal(
                    next_step="clarify",
                    clarification="confirm_quantity_basis",
                    pending_offer_minor=amount,
                )
            total = Decimal(amount) * quantity
            if total != total.to_integral_value() or not 0 < total <= MAX_MONEY:
                return Proposal(next_step="clarify", clarification="confirm_price")
            amount = int(total)
        return Proposal(next_step="evaluate_price", bid_total_minor=amount)
    if result.intent == "product_question":
        excerpt = result.evidence_text
        if context and excerpt and excerpt in context.product_description:
            return Proposal(next_step="answer_product", public_excerpt=excerpt)
        return Proposal(next_step="clarify", clarification="describe_request")
    if result.intent == "explanation_question":
        return Proposal(next_step="explain_offer")
    if result.intent == "ask_price":
        return Proposal(next_step="evaluate_price")
    if result.intent == "acceptance_clear":
        return Proposal(next_step="prepare_summary")
    if result.intent == "acceptance_ambiguous":
        return Proposal(next_step="clarify", clarification="confirm_acceptance")
    if result.intent == "request_seller":
        return Proposal(next_step="ask_wait_consent")
    return Proposal(next_step="continue")
