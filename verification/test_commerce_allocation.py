"""Conservation, bounded exact arithmetic and permitted refund components."""

from itertools import permutations
import random
import pytest
from api.modules.commerce import allocation as a
from api.modules.catalog.precision import MAX_MONEY


def test_agreed_delivery_example_and_refund_reasons():
    shares = a.allocate_delivery(150000, {"clothes": 1000000, "shoes": 500000})
    assert shares == {"clothes": 100000, "shoes": 50000}
    assert a.original_delivery_refund(shares["shoes"], reason="seller_fault") == 50000
    assert a.original_delivery_refund(shares["shoes"], reason="change_of_mind") == 0


def test_remainders_are_stable_under_reordering_and_zero_lines_get_nothing():
    items = [("b", 1), ("a", 1), ("c", 1), ("free", 0)]
    for order in permutations(items):
        assert a.allocate_delivery(2, dict(order)) == {
            "a": 1,
            "b": 1,
            "c": 0,
            "free": 0,
        }


def test_generated_allocations_conserve_money_and_stay_within_one_kobo():
    rng = random.Random(728)
    for _ in range(300):
        weights = {
            str(i): rng.randrange(1, 10**12) for i in range(rng.randrange(1, 40))
        }
        fee = rng.randrange(MAX_MONEY + 1)
        shares = a.allocate_delivery(fee, weights)
        assert sum(shares.values()) == fee
        total = sum(weights.values())
        for key, value in shares.items():
            assert 0 <= value <= fee
            assert abs(value * total - fee * weights[key]) < total


@pytest.mark.parametrize("value", [-1, 1.5, True, "100", MAX_MONEY + 1])
def test_invalid_money_is_rejected(value):
    with pytest.raises(ValueError):
        a.allocate_delivery(value, {"line": 100})
    with pytest.raises(ValueError):
        a.item_commission(value, waiver_eligible=False)


def test_zero_and_invalid_baskets_are_explicit():
    assert a.allocate_delivery(0, {"a": 0}) == {"a": 0}
    for fee, items in [
        (1, {"a": 0}),
        (0, {}),
        (1, {"": 10}),
        (1, {"a": -1}),
        (1, {"a": MAX_MONEY, "b": 1}),
    ]:
        with pytest.raises(ValueError):
            a.allocate_delivery(fee, items)


def test_commission_uses_final_item_amount_and_explicit_waiver():
    assert a.item_commission(1000000, waiver_eligible=False) == 30000
    assert a.item_commission(1000000, waiver_eligible=True) == 0
    assert a.item_commission(50, waiver_eligible=False) == 2
    assert a.item_commission(49, waiver_eligible=False) == 1
    assert (
        a.item_commission(MAX_MONEY, waiver_eligible=False)
        == (MAX_MONEY * 3 + 50) // 100
    )
    with pytest.raises(ValueError):
        a.item_commission(100, waiver_eligible=None)
    with pytest.raises(ValueError):
        a.original_delivery_refund(100, reason="unreviewed")


def test_discount_and_commission_use_distinct_bases():
    lines = a.promotion_breakdown(
        {"clothes": 1000000, "shoes": 500000},
        discount_minor=150000,
        eligible_keys=frozenset({"clothes", "shoes"}),
        provider_fees_minor={"clothes": 18000, "shoes": 9000},
        waiver_eligible=False,
    )
    assert lines["clothes"] == {
        "commission_basis_minor": 1000000,
        "discount_minor": 100000,
        "paid_merchandise_minor": 900000,
        "commission_minor": 30000,
        "provider_fee_minor": 18000,
        "seller_net_minor": 852000,
    }
    assert lines["shoes"]["discount_minor"] == 50000
    assert sum(v["discount_minor"] for v in lines.values()) == 150000
    for line in lines.values():
        assert (
            line["paid_merchandise_minor"]
            == line["seller_net_minor"]
            + line["commission_minor"]
            + line["provider_fee_minor"]
        )


def test_negotiated_9000_promotion_1000_keeps_270_commission_and_half_refund():
    line = a.promotion_breakdown(
        {"item": 900000},
        discount_minor=100000,
        eligible_keys=frozenset({"item"}),
        provider_fees_minor={"item": 0},
        waiver_eligible=False,
    )["item"]
    assert line["paid_merchandise_minor"] == 800000
    assert line["commission_minor"] == 27000
    assert a.cumulative_refund(
        paid_merchandise_minor=800000,
        original_commission_minor=27000,
        allocated_delivery_minor=100000,
        purchased_quantity="10",
        refunded_quantity="5",
        seller_fault_quantity="5",
    ) == {
        "merchandise_refund_minor": 400000,
        "commission_reversal_minor": 13500,
        "original_delivery_refund_minor": 50000,
    }


def test_discount_is_only_for_explicit_eligible_lines():
    assert a.allocate_discount(1, {"a": 1, "b": 1}, eligible_keys=frozenset({"b"})) == {
        "a": 0,
        "b": 1,
    }
    assert a.allocate_discount(0, {"a": 0}, eligible_keys=frozenset()) == {"a": 0}
    for discount, eligible in [
        (1, frozenset()),
        (3, frozenset({"a"})),
        (0, frozenset({"missing"})),
    ]:
        with pytest.raises(ValueError):
            a.allocate_discount(discount, {"a": 2}, eligible_keys=eligible)


def test_shortfalls_and_unknown_provider_fees_fail_closed_even_during_waiver():
    for waiver in [True, False]:
        with pytest.raises(ValueError, match="cannot cover"):
            a.promotion_breakdown(
                {"a": 100},
                discount_minor=99,
                eligible_keys=frozenset({"a"}),
                provider_fees_minor={"a": 2},
                waiver_eligible=waiver,
            )
    with pytest.raises(ValueError, match="Confirmed"):
        a.promotion_breakdown(
            {"a": 100},
            discount_minor=0,
            eligible_keys=frozenset(),
            provider_fees_minor={},
            waiver_eligible=False,
        )
    with pytest.raises(ValueError):
        a.promotion_breakdown(
            {"a": 100},
            discount_minor=0,
            eligible_keys=frozenset(),
            provider_fees_minor={"a": None},
            waiver_eligible=False,
        )


def test_cumulative_rounding_conserves_last_kobo_and_mixed_fault_does_not_overrefund():
    def result(q, fault="0"):
        return a.cumulative_refund(
            paid_merchandise_minor=100,
            original_commission_minor=3,
            allocated_delivery_minor=10,
            purchased_quantity="3",
            refunded_quantity=q,
            seller_fault_quantity=fault,
        )

    entitlements = [result(str(q)) for q in range(4)]
    assert [e["merchandise_refund_minor"] for e in entitlements] == [0, 33, 67, 100]
    assert [e["commission_reversal_minor"] for e in entitlements] == [0, 1, 2, 3]
    assert result("3", "1")["original_delivery_refund_minor"] == 3
    assert result("3", "3")["original_delivery_refund_minor"] == 10
    for q, fault in [("4", "0"), ("-1", "0"), ("1", "2")]:
        with pytest.raises(ValueError):
            result(q, fault)
