"""Deterministic, exact-money evaluation over trusted server snapshots only.

Never pass Snapshot, Memory or Audit to a public-response generator. PublicDecision
is the allowlisted output. Untrusted text has no input field in this module.
"""

from dataclasses import dataclass
from typing import Literal
from api.modules.catalog.precision import MAX_MONEY
from api.modules.conversations.schemas import Rules

VERSION = "pricepal-v3"
SMALL_GAP_BPS = 500
MOVEMENT_BPS = 100


@dataclass(frozen=True)
class Snapshot:
    asking: int
    minimum: int | None
    negotiable: bool
    # Server-verified scarcity: available shared stock <= twice selected quantity.
    scarce: bool = False
    # Unknown until authoritative same-store completed-purchase data is available.
    completed_purchases: int | None = None
    large_order_eligible: bool = False
    comparable_total_minor: int | None = None

    def __post_init__(self):
        if any(
            type(v) is not bool
            for v in (self.negotiable, self.scarce, self.large_order_eligible)
        ):
            raise ValueError("Snapshot flags must be verified booleans")
        if self.comparable_total_minor is not None:
            money(self.comparable_total_minor)
        money(self.asking)
        if self.negotiable:
            money(self.minimum)
            if self.minimum > self.asking:
                raise ValueError("Invalid private price boundary")
        if self.completed_purchases is not None and (
            type(self.completed_purchases) is not int or self.completed_purchases < 0
        ):
            raise ValueError("Invalid trusted purchase count")


def money(value):
    if type(value) is not int or not 0 < value <= MAX_MONEY:
        raise ValueError("Price must be a positive exact integer kobo amount")


@dataclass(frozen=True)
class Memory:
    highest_bid: int | None = None
    counter: int | None = None


@dataclass(frozen=True)
class Request:
    bid: int | None = None
    ready_if_approved: bool = False
    consent_to_wait: bool = False

    def __post_init__(self):
        if self.bid is not None:
            money(self.bid)
        if (
            type(self.ready_if_approved) is not bool
            or type(self.consent_to_wait) is not bool
        ):
            raise ValueError("Readiness and waiting require explicit booleans")


@dataclass(frozen=True)
class PublicDecision:
    action: Literal[
        "counter", "price_authorized", "ask_readiness", "ask_wait", "review_eligible"
    ]
    total_minor: int
    reasons: tuple[str, ...]
    # No offer ID/expiry/acceptance: P-03 owns authoritative offers/agreements.
    stock_secured: bool = False


@dataclass(frozen=True)
class Audit:
    version: str
    target: int
    gap_minor: int
    gap_bps_ceiling: int
    intent_score: int
    review_limit_bps: int


@dataclass(frozen=True)
class Result:
    public: PublicDecision
    memory: Memory
    audit: Audit


def evaluate(snapshot: Snapshot, rules: Rules, request: Request, memory=Memory()):
    if not rules.automatic_sales:
        raise ValueError("Automatic selling is disabled")
    floor = snapshot.minimum if snapshot.negotiable else snapshot.asking
    room = snapshot.asking - floor
    for previous in (memory.highest_bid, memory.counter):
        if previous is not None:
            money(previous)
    if memory.counter is not None and not floor <= memory.counter <= snapshot.asking:
        raise ValueError("History does not match the current pricing snapshot")

    # Discount fractions apply to available headroom, never to the private floor.
    budget = {"firm": 1000, "balanced": 2500, "flexible": 4000}[rules.style]
    reasons = ["selected_quantity", "merchant_pricing"]
    # Earlier priorities have greater influence; no free gifts or claimed benefits.
    for rank, priority in enumerate(rules.priorities):
        weight = max(1, 5 - rank)
        if priority == "protect_margin":
            budget -= 100 * weight
        elif priority == "close_sales":
            budget += 100 * weight
        elif priority == "new_customers" and snapshot.completed_purchases == 0:
            budget += 150 * weight
            reasons.append("introductory_pricing")
        elif priority == "loyalty" and (snapshot.completed_purchases or 0) >= 2:
            budget += 150 * weight
            reasons.append("loyalty_pricing")
        elif priority == "larger_orders" and snapshot.large_order_eligible:
            budget += 150 * weight
            reasons.append("quantity_pricing")
    if snapshot.scarce:
        budget -= 1000
        reasons.append("current_availability")
    if snapshot.negotiable and snapshot.comparable_total_minor is not None:
        # A bounded market signal adjusts headroom allocation, never the floor.
        delta = (
            (snapshot.asking - snapshot.comparable_total_minor)
            * 10000
            // snapshot.asking
        )
        budget += max(-500, min(500, delta))
        reasons.append("market_context")
    budget = max(0, min(6000, budget))
    target = snapshot.asking - room * budget // 10000
    initial = snapshot.asking - room * budget // 20000
    current = memory.counter if memory.counter is not None else initial
    # A verified context change cannot accidentally push a counter below target.
    current = max(current, target)
    bid = request.bid
    highest = max(x for x in (memory.highest_bid, bid, 0) if x is not None) or None
    movement = bool(
        bid is not None
        and memory.highest_bid is not None
        and bid - memory.highest_bid
        >= max(1, (snapshot.asking * MOVEMENT_BPS + 9999) // 10000)
    )
    # Specific validated selection=2; explicit readiness=3; movement=2. First-time
    # buyers qualify without history. This is screening, not a payment guarantee.
    score = 2 + 3 * request.ready_if_approved + 2 * movement
    gap = max(0, floor - bid) if bid is not None else 0
    gap_bps = (gap * 10000 + floor - 1) // floor if gap else 0
    review_limit = min(SMALL_GAP_BPS, rules.below_minimum_review_bps)
    audit = Audit(VERSION, target, gap, gap_bps, score, review_limit)

    def result(action, total, explanation):
        return Result(
            PublicDecision(action, total, tuple(explanation)),
            Memory(highest, total),
            audit,
        )

    if (
        snapshot.negotiable
        and gap
        and review_limit
        and gap * 10000 <= floor * review_limit
    ):
        if not request.ready_if_approved:
            return result("ask_readiness", current, ["confirm_readiness"])
        if not request.consent_to_wait:
            return result("ask_wait", current, ["consent_to_wait"])
        if score >= 5:
            # Eligibility is not approval and not an automatic merchant interruption.
            # The transactional service records buyer consent/review atomically.
            return result("review_eligible", current, ["seller_review_required"])
    if bid is not None and bid >= target:
        return result("price_authorized", min(bid, current), reasons)
    if movement and snapshot.negotiable:
        current -= (current - target + 1) // 2
        reasons.append("buyer_movement")
    return result("counter", current, reasons)
