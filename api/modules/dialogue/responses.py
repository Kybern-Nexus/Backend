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


def offer(context, total, reasons=(), *, existing=False):
    lead = (
        f"The current offer is {money(total)} for {selection(context)}."
        if existing
        else f"How about {money(total)} for {selection(context)}?"
    )
    allowed = {
        "introductory_pricing": "I’ve taken your first purchase with this store into account—we hope to welcome you back.",
        "loyalty_pricing": "Your previous purchases with this store have been taken into account.",
        "quantity_pricing": "The quantity you’re buying has been taken into account.",
        "current_availability": "Available stock for this selection is currently limited.",
        "market_context": "Current comparable public listings have been taken into account.",
        "buyer_movement": "I’ve made a little more room after your revised offer.",
    }
    explanation = " ".join(allowed[r] for r in reasons if r in allowed)
    if not explanation:
        explanation = (
            "That total is based on the store’s pricing for this product and quantity."
        )
    return f"{lead} {explanation} {OFFER_NOTICE}"


def product_answer(excerpt):
    return (
        f"The product listing says: “{excerpt}” "
        "That’s the seller’s listing information. For details it doesn’t cover, "
        "you can ask the seller. Prices and deal conditions are confirmed in the offer summary."
    )
