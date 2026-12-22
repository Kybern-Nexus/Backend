"""Treat model extraction as untrusted; ground exact amounts in buyer text."""

import re
from decimal import Decimal, InvalidOperation

from api.modules.catalog.precision import MAX_MONEY

from .contracts import Interpretation, Proposal

_AMBIGUOUS = {"ok", "okay", "yes", "sure", "fine", "alright", "cool", "nice"}
_GREETINGS = {
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
    "how far",
    "howfar",
    "yo",
    "sup",
}
_ASK_PRICE_RE = re.compile(
    r"^(?:how\s+much(?:\s+last|\s+final|\s+is\s+it|\s+be\s+last)?|"
    r"(?:what(?:'s|s|\s+is)\s+)?(?:your\s+)?(?:best|last|final)\s+price|"
    r"last\s+price|best\s+price|final\s+price|how\s+much\s+you\s+go\s+collect)\??$",
    re.IGNORECASE,
)
_FAST_OFFER_RE = re.compile(
    r"^(?:(?:abeg|please|pls|plz|can\s+(?:i|u|you)\s+(?:do|pay|take)|"
    r"i\s+(?:have|get|can\s+pay|can\s+do|offer|want\s+to\s+pay)|"
    r"how\s+about|what\s+about|make\s+(?:it|am)|do|take|offer|pay|will\s+you\s+take|go\s+with)\s+)*"
    r"((?:(?:₦|NGN|N|#)\s*)?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?[kK]?)"
    r"(?:\s*(?:naira|only|last|final|cash|now|abeg|please|pls|for\s+me|for\s+it))*\??$",
    re.IGNORECASE,
)
_AMOUNT = re.compile(
    r"(?:(?:₦|NGN|N|#)\s*)?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+))(?:\.([0-9]{1,2}))?([kK])?",
    re.IGNORECASE,
)


def fast_interpret(text: str, context=None) -> Interpretation | None:
    """Zero-latency deterministic fast path for unmistakable buyer messages.

    Skips LLM Call #1 for plain offers, last-price asks, and simple greetings,
    cutting Marts reply latency in half while keeping exact grounded amounts.
    """
    if not text or (context and context.pending_offer_minor):
        return None
    cleaned = text.strip()
    normalized = cleaned.lower().rstrip(".! ")
    if normalized in _AMBIGUOUS:
        return Interpretation(intent="acceptance_ambiguous", certainty="clear")
    if normalized in _GREETINGS:
        return Interpretation(intent="other", certainty="clear")
    if _ASK_PRICE_RE.fullmatch(cleaned):
        return Interpretation(intent="ask_price", certainty="clear")

    # Fast-path clean numeric / Naira offer when single unit (basis unambiguous)
    try:
        qty = Decimal(context.quantity) if context else Decimal(1)
    except InvalidOperation:
        qty = None
    if qty == Decimal(1):
        m = _FAST_OFFER_RE.fullmatch(cleaned)
        if m:
            quote = m.group(1).strip()
            if grounded_amount(cleaned, quote) is not None:
                return Interpretation(
                    intent="make_offer",
                    price_text=quote,
                    price_basis="selection_total",
                    certainty="clear",
                )
    return None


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
        if context and excerpt:
            searchable = "\n".join(
                part
                for part in (
                    context.product_description,
                    getattr(context, "store_fulfilment", ""),
                    getattr(context, "available_variants", ""),
                    getattr(context, "return_policy_summary", ""),
                )
                if part
            )
            if excerpt in searchable or excerpt.lower() in searchable.lower():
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
