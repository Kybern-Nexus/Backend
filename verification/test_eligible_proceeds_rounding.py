"""Complementary held/releasable shares conserve every kobo, including tiny totals."""

from fractions import Fraction
import pytest
from api.modules.commerce.allocation import cumulative_eligible_proceeds


def test_tiny_net_does_not_round_both_complements_up():
    assert (
        cumulative_eligible_proceeds(
            seller_net_minor=2,
            purchased_quantity="1",
            blocked_quantity="0.25",
            blocked_minor=1,
            released_quantity="0.75",
        )
        == 1
    )


def test_full_eligible_share_plus_actual_hold_always_conserves_original_net():
    for net in range(101):
        for blocked in range(1, 4):
            frac = Fraction(net * blocked, 4)
            held = (2 * frac.numerator + frac.denominator) // (2 * frac.denominator)
            got = cumulative_eligible_proceeds(
                seller_net_minor=net,
                purchased_quantity="4",
                blocked_quantity=str(blocked),
                blocked_minor=held,
                released_quantity=str(4 - blocked),
            )
            assert got + held == net
            previous = 0
            for qty in range(5 - blocked):
                amount = cumulative_eligible_proceeds(
                    seller_net_minor=net,
                    purchased_quantity="4",
                    blocked_quantity=str(blocked),
                    blocked_minor=held,
                    released_quantity=str(qty),
                )
                assert previous <= amount <= net - held
                previous = amount


def test_invalid_eligible_scope_cannot_create_proceeds():
    with pytest.raises(ValueError):
        cumulative_eligible_proceeds(
            seller_net_minor=2,
            purchased_quantity="1",
            blocked_quantity="0.25",
            blocked_minor=3,
            released_quantity="0.75",
        )
