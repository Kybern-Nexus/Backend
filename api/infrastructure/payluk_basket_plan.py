"""Immutable multi-item payment plans; no funding, fee or release authority."""

from dataclasses import dataclass, field
from uuid import UUID

from api.modules.catalog.precision import MAX_MONEY
from api.modules.commerce.allocation import DELIVERY_POLICY, allocate_delivery, money
from api.modules.commerce.service import MAX_ITEMS


@dataclass(frozen=True, repr=False)
class BasketLine:
    line_key: str
    ordinal: int
    title: str
    amount_minor: int
    commission_basis_minor: int
    delivery_minor: int


@dataclass(frozen=True, repr=False)
class BasketPlan:
    lines: tuple[BasketLine, ...] = field(repr=False)
    merchandise_minor: int
    delivery_minor: int
    total_minor: int
    currency: str = "NGN"
    protocol: str = "payluk-item-plan-v1"

    def public_items(self):
        # Internal line keys remain exclusively in application provenance.
        return [
            {"title": line.title, "amount_minor": line.amount_minor}
            for line in self.lines
        ]


def label(value, limit):
    if not isinstance(value, str):
        raise ValueError("A meaningful item name is required")
    result = " ".join(
        "".join(c for c in value if c.isprintable() or c.isspace()).split()
    )
    if not result:
        raise ValueError("A meaningful item name is required")
    return result[:limit]


def build(snapshot, *, minimum_minor=100000):
    """Freeze the already approved cart; never guess tax, fee or credit effects."""
    money(minimum_minor)
    if minimum_minor < 100000:
        raise ValueError(
            "Configured minimum cannot bypass the provider's ₦1,000 minimum"
        )
    if not isinstance(snapshot, dict) or snapshot.get("currency") != "NGN":
        raise ValueError("NGN order terms are required")
    if snapshot.get("store_credit"):
        raise ValueError("Store-credit funding needs its own verified payment contract")
    items = snapshot.get("items")
    if not isinstance(items, list) or not 2 <= len(items) <= MAX_ITEMS:
        raise ValueError("A multi-item plan requires two or more order lines")
    fulfilment = snapshot.get("fulfilment") or {}
    if not isinstance(fulfilment, dict):
        raise ValueError("Known fulfilment terms are required")
    if fulfilment.get("method") not in {"pickup", "delivery"}:
        raise ValueError("Known pickup or delivery terms are required")
    fee = money(snapshot.get("fulfilment_fee_minor"))
    allocation = snapshot.get("delivery_allocation")
    shares = allocation.get("items") if isinstance(allocation, dict) else None
    if fulfilment["method"] == "pickup":
        if fee or allocation:
            raise ValueError("Pickup cannot hide an additional delivery charge")
        shares = {item.get("key"): 0 for item in items if isinstance(item, dict)}
    if not isinstance(shares, dict) or (
        fulfilment["method"] == "delivery"
        and allocation.get("policy") != DELIVERY_POLICY
    ):
        raise ValueError("The original delivery allocation is required")
    lines = []
    seen = set()
    for ordinal, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError("Invalid order line")
        key = item.get("key")
        if not isinstance(key, str) or str(UUID(key)) != key or key in seen:
            raise ValueError("Unique immutable order line keys are required")
        seen.add(key)
        amount = money(item.get("total_minor"))
        basis = money(item.get("agreed_total_minor", amount))
        if amount < 100:
            raise ValueError("Each escrow item must total at least ₦1 before delivery")
        if basis < amount:
            raise ValueError("Promotion cannot increase the original agreed price")
        share = money(shares.get(key))
        name = label(item.get("product_name"), 75)
        variant = label(item.get("variant_name"), 30)
        title = f"{ordinal}. {name} · {variant}"[:120]
        lines.append(BasketLine(key, ordinal, title, amount, basis, share))
    if set(shares) != seen or sum(line.delivery_minor for line in lines) != fee:
        raise ValueError("Delivery allocation must conserve the one store charge")
    if fulfilment["method"] == "delivery" and shares != allocate_delivery(
        fee, {line.line_key: line.commission_basis_minor for line in lines}
    ):
        raise ValueError("Delivery shares must match the original agreed-price policy")
    subtotal = money(sum(line.amount_minor for line in lines))
    total = money(snapshot.get("known_total_minor"))
    if (
        subtotal < minimum_minor
        or subtotal + fee > MAX_MONEY
        or total != subtotal + fee
    ):
        raise ValueError("The payment must match the complete quoted order")
    return BasketPlan(tuple(lines), subtotal, fee, total)


def bind_milestones(plan, records, *, seller_id):
    """Match provider children one-to-one; array order is never item identity."""
    from api.infrastructure.payluk_api import identifier, minor_units

    identifier(seller_id)
    if (
        not isinstance(plan, BasketPlan)
        or not isinstance(records, list)
        or len(records) != len(plan.lines)
    ):
        raise ValueError("All original item milestones are required")
    by_title = {line.title: line for line in plan.lines}
    bound, seen_ids = {}, set()
    for record in records:
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("title"), str)
            or record["title"] not in by_title
        ):
            raise ValueError("Provider returned an unrelated item milestone")
        ident = identifier(record.get("id"))
        line = by_title[record["title"]]
        if ident in seen_ids or line.line_key in bound:
            raise ValueError("Duplicate provider milestone binding")
        if minor_units(record.get("amount")) != line.amount_minor:
            raise ValueError("Provider item amount changed")
        if (
            record.get("customerId") is not None
            and record.get("customerId") != seller_id
        ):
            raise ValueError("A milestone cannot change the store beneficiary")
        if record.get("status") != "PENDING" or record.get("releasedAt") is not None:
            raise ValueError("A new item milestone must still be held")
        seen_ids.add(ident)
        bound[line.line_key] = ident
    return bound


def require_complete_held_scope(binding, states, selected_keys):
    """Guard the documented parent resolution; never authorize a financial write.

    Until a selective endpoint is verified, a parent resolution can cover only
    the complete remaining held set. Already released lines are not reselected.
    """
    from api.infrastructure.payluk_api import identifier

    if not isinstance(binding, dict) or not binding or not isinstance(states, dict):
        raise ValueError("A complete original milestone binding is required")
    if not isinstance(selected_keys, frozenset) or not selected_keys:
        raise ValueError("Explicit original item scope is required")
    ids = [identifier(value) for value in binding.values()]
    if len(ids) != len(set(ids)) or set(states) != set(ids):
        raise ValueError("Every original child needs one canonical state")
    if any(
        not isinstance(state, str)
        or state not in {"PENDING", "RELEASED", "REFUNDED", "SPLIT"}
        for state in states.values()
    ):
        raise ValueError("Uncertain provider state requires review")
    held = frozenset(
        key for key, ident in binding.items() if states[ident] == "PENDING"
    )
    if selected_keys != held:
        raise ValueError("Parent resolution would change unrelated held items")
