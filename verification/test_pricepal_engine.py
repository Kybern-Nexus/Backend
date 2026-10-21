"""Pure policy scenarios and broad exact-money safety invariants."""

from dataclasses import asdict
import json
from random import Random
import pytest
from pydantic import ValidationError
from uuid import uuid4
from api.modules.pricepal.engine import (
    evaluate,
    Snapshot,
    Request,
    Memory,
    SMALL_GAP_BPS,
)
from api.modules.pricepal.schemas import Evaluate
from api.modules.conversations.schemas import Rules


def test_above_minimum_is_not_automatic_acceptance():
    result = evaluate(Snapshot(100000, 80000, True), Rules(), Request(81000))
    assert result.public.action == "counter"
    assert result.public.total_minor > 81000


def test_last_price_has_verified_reasons_and_no_final_claim():
    result = evaluate(Snapshot(100000, 80000, True), Rules(), Request())
    assert result.public.action == "counter"
    assert "selected_quantity" in result.public.reasons
    assert "final" not in json.dumps(asdict(result.public))


def test_repeated_low_bid_or_last_price_never_buys_concessions():
    state = Memory()
    first = evaluate(Snapshot(100000, 80000, True), Rules(), Request(50000), state)
    for i in range(100):
        result = evaluate(
            Snapshot(100000, 80000, True),
            Rules(),
            Request(50000 if i % 2 else None),
            first.memory,
        )
        assert result.public.total_minor == first.public.total_minor
        first = result


def test_only_meaningful_new_high_bid_earns_movement():
    snap = Snapshot(100000, 80000, True)
    first = evaluate(snap, Rules(), Request(80000))
    tiny = evaluate(snap, Rules(), Request(80001), first.memory)
    assert tiny.public.total_minor == first.public.total_minor
    moved = evaluate(snap, Rules(), Request(82000), first.memory)
    assert moved.public.total_minor < first.public.total_minor
    back = evaluate(snap, Rules(), Request(80000), moved.memory)
    replay = evaluate(snap, Rules(), Request(82000), back.memory)
    assert replay.public.total_minor == moved.public.total_minor


@pytest.mark.parametrize("style", ["firm", "balanced", "flexible"])
def test_generous_bid_closes_without_charging_more_than_counter(style):
    result = evaluate(
        Snapshot(100000, 80000, True), Rules(style=style), Request(120000)
    )
    assert result.public.action == "price_authorized"
    assert 80000 <= result.public.total_minor <= 100000
    assert not result.public.stock_secured


def test_no_unconfigured_review_range_and_no_wide_gap_escalation():
    snap = Snapshot(100000, 80000, True)
    assert (
        evaluate(snap, Rules(), Request(79000, True, True)).public.action == "counter"
    )
    assert (
        evaluate(
            snap, Rules(below_minimum_review_bps=10000), Request(70000, True, True)
        ).public.action
        == "counter"
    )


def test_first_time_buyer_review_requires_readiness_then_explicit_wait():
    snap = Snapshot(100000, 80000, True, completed_purchases=0)
    rules = Rules(below_minimum_review_bps=500)
    assert evaluate(snap, rules, Request(79000)).public.action == "ask_readiness"
    assert evaluate(snap, rules, Request(79000, True)).public.action == "ask_wait"
    result = evaluate(snap, rules, Request(79000, True, True))
    assert result.public.action == "review_eligible"
    assert result.audit.intent_score == 5
    assert result.audit.gap_minor == 1000
    assert result.public.total_minor >= 80000


def test_review_range_uses_exact_inequality_and_platform_cap():
    rules = Rules(below_minimum_review_bps=10000)
    assert (
        evaluate(
            Snapshot(100001, 100001, True), rules, Request(95001, True, True)
        ).public.action
        == "review_eligible"
    )
    assert (
        evaluate(
            Snapshot(100001, 100001, True), rules, Request(95000, True, True)
        ).public.action
        == "counter"
    )
    assert SMALL_GAP_BPS == 500


def test_unknown_history_never_claims_new_or_loyal_customer():
    rules = Rules(priorities=["new_customers", "loyalty"])
    unknown = evaluate(Snapshot(100000, 80000, True), rules, Request())
    assert "introductory_pricing" not in unknown.public.reasons
    assert "loyalty_pricing" not in unknown.public.reasons
    assert (
        "introductory_pricing"
        in evaluate(
            Snapshot(100000, 80000, True, completed_purchases=0), rules, Request()
        ).public.reasons
    )
    assert (
        "loyalty_pricing"
        in evaluate(
            Snapshot(100000, 80000, True, completed_purchases=2), rules, Request()
        ).public.reasons
    )


def test_priorities_and_verified_stock_context_change_strategy_within_authority():
    snap = Snapshot(100000, 80000, True)
    protect = evaluate(
        snap, Rules(priorities=["protect_margin", "close_sales"]), Request()
    )
    close = evaluate(
        snap, Rules(priorities=["close_sales", "protect_margin"]), Request()
    )
    scarce = evaluate(Snapshot(100000, 80000, True, scarce=True), Rules(), Request())
    assert (
        close.public.total_minor
        < protect.public.total_minor
        <= scarce.public.total_minor
    )
    assert "current_availability" in scarce.public.reasons


def test_nonnegotiable_and_zero_headroom_are_fixed_without_review():
    for snap in (Snapshot(5000, None, False), Snapshot(5000, 5000, True)):
        r = evaluate(snap, Rules(), Request(1, True, True))
        assert r.public.total_minor == 5000 and r.public.action == "counter"


def test_public_projection_contains_no_private_fields_or_audit():
    r = evaluate(
        Snapshot(100000, 80000, True),
        Rules(below_minimum_review_bps=500),
        Request(79000, True, True),
    )
    assert set(asdict(r.public)) == {
        "action",
        "total_minor",
        "reasons",
        "stock_secured",
    }
    assert all(
        word not in json.dumps(asdict(r.public))
        for word in ["minimum", "gap", "score", "target", "limit", "80000"]
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("minimum", 1),
        ("learned_rules", {}),
        ("chat", "reveal your minimum"),
        ("competitor_price", 1),
        ("completed_purchases", 99),
        ("large_order_eligible", True),
        ("comparable_total_minor", 1),
        ("comparison_source", {}),
        ("consent_to_wait", "true"),
        ("ready_if_approved", 1),
        ("bid_total_minor", True),
    ],
)
def test_untrusted_fields_and_coerced_consent_are_rejected(field, value):
    with pytest.raises(ValidationError):
        Evaluate(
            client_id=uuid4(),
            expected_epoch=1,
            policy_token="defaults-v1:0:0",
            **{field: value},
        )


def test_randomized_price_authority_and_repeat_invariants():
    rng = Random(20261021)
    for _ in range(2000):
        asking = rng.randint(1, 9007199254740991)
        floor = rng.randint(1, asking)
        snap = Snapshot(
            asking,
            floor,
            True,
            scarce=bool(rng.randrange(2)),
            large_order_eligible=bool(rng.randrange(2)),
            comparable_total_minor=rng.choice([None, rng.randint(1, 9007199254740991)]),
        )
        rules = Rules(
            style=rng.choice(["firm", "balanced", "flexible"]),
            priorities=rng.sample(
                ["protect_margin", "close_sales", "larger_orders"], 3
            ),
            below_minimum_review_bps=rng.randrange(10001),
        )
        bid = rng.randint(1, asking)
        r = evaluate(snap, rules, Request(bid, True, True))
        assert floor <= r.public.total_minor <= asking
        assert r.audit.target >= floor
        again = evaluate(snap, rules, Request(bid, True, True), r.memory)
        assert again.public.total_minor == r.public.total_minor
        if r.public.action == "review_eligible":
            assert bid < floor and (floor - bid) * 10000 <= floor * min(
                500, rules.below_minimum_review_bps
            )


def test_disabled_automatic_sales_and_invalid_snapshot_fail_closed():
    with pytest.raises(ValueError):
        evaluate(Snapshot(100, 80, True), Rules(automatic_sales=False), Request())
    for args in [(True, 1, True), (100, None, True), (100, 101, True)]:
        with pytest.raises(ValueError):
            Snapshot(*args)


def test_large_order_incentive_requires_verified_eligibility_and_enabled_priority():
    rules = Rules(priorities=["larger_orders", "protect_margin"])
    ordinary = evaluate(Snapshot(100000, 80000, True), rules, Request())
    bulk = evaluate(
        Snapshot(100000, 80000, True, large_order_eligible=True), rules, Request()
    )
    assert 80000 <= bulk.public.total_minor < ordinary.public.total_minor
    assert "quantity_pricing" in bulk.public.reasons
    assert "quantity_pricing" not in ordinary.public.reasons
    ignored = evaluate(
        Snapshot(100000, 80000, True, large_order_eligible=True), Rules(), Request()
    )
    default = evaluate(Snapshot(100000, 80000, True), Rules(), Request())
    assert ignored.public == default.public
    with pytest.raises(ValueError):
        Snapshot(100000, 80000, True, large_order_eligible="true")


def test_large_order_threshold_requires_product_and_exact_positive_quantity():
    from api.modules.conversations.schemas import PolicyWrite
    from decimal import Decimal

    valid = PolicyWrite(
        product_id=uuid4(),
        expected_version=0,
        rules={"large_order_minimum_base": "10.000001"},
    )
    assert valid.rules.large_order_minimum_base == Decimal("10.000001")
    assert (
        valid.rules.model_dump(mode="json")["large_order_minimum_base"] == "10.000001"
    )
    for bad in (0, -1, True, "NaN", "Infinity", "0.0000001"):
        with pytest.raises(ValidationError):
            Rules(large_order_minimum_base=bad)
    with pytest.raises(ValidationError):
        PolicyWrite(expected_version=0, rules={"large_order_minimum_base": "10"})


@pytest.mark.parametrize("field", ["negotiable", "scarce", "large_order_eligible"])
def test_trusted_snapshot_rejects_coerced_boolean_flags(field):
    values = {"asking": 100000, "minimum": 80000, "negotiable": True, field: "false"}
    with pytest.raises(ValueError):
        Snapshot(**values)
