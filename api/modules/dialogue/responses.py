"""Render authorized facts; raw model prose, audits and floors have no input here."""

OFFER_NOTICE = "Review the offer’s conditions and expiry below. Stock is not held by this conversation."


def money(minor):
    whole, fraction = divmod(minor, 100)
    return f"₦{whole:,}.{fraction:02d}"


def selection(context):
    return f"{context.quantity.rstrip('0').rstrip('.') if '.' in context.quantity else context.quantity} {context.unit_name} of {context.product_name}"


def unavailable():
    return (
        "I’m temporarily unable to respond. You can still use the offer controls "
        "below or ask the seller to continue. No deal has been accepted."
    )


def clarification(context, kind):
    return {
        "confirm_price": "What amount would you like to offer for this selection?",
        "confirm_quantity_basis": "Is that your total offer for the whole selection, or a price per unit?",
        "confirm_acceptance": "Would you like to take the current offer? I can help you review the deal summary before you confirm.",
        "describe_request": f"Could you clarify what you’d like for {selection(context)}?",
    }[kind]


def offer(context, total, reasons=(), *, existing=False, alt_variant=None):
    lead = (
        f"How about {money(total)} for {selection(context)}? That offer is still open whenever you’re ready."
        if existing
        else f"How about {money(total)} for {selection(context)} — does that work for you?"
    )
    allowed = {
        "introductory_pricing": "I factored in a warm welcome rate for your first order with us.",
        "loyalty_pricing": "I factored in a little extra room since you’ve shopped with us before.",
        "quantity_pricing": "That reflects the quantity you’re picking up.",
        "current_availability": "Stock on this option is running a bit low right now.",
        "market_context": "It’s priced competitively for this item right now.",
        "buyer_movement": "Thanks for coming up a bit — I stretched the price as far as I can.",
    }
    explanation = " ".join(allowed[r] for r in reasons if r in allowed)
    if not explanation:
        explanation = "That’s based on the store’s current pricing for this quantity."
    parts = [lead, explanation]
    if alt_variant:
        parts.append(
            f"If you’re looking for a lower budget, {alt_variant['name']} is also available at {money(alt_variant['asking_price_minor'])}."
        )
    return " ".join(parts)


def product_answer(excerpt):
    return (
        f"Here’s what the store listed: {excerpt}. "
        "Feel free to ask anything else or drop an offer whenever you’re ready!"
    )
