"""Comparison provenance gates and exact-money market influence."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
import pytest
from api.modules.pricepal.comparisons import (
    ComparisonScope,
    Comparison,
    load_comparison,
    MAX_AGE,
)
from api.modules.pricepal.engine import evaluate, Snapshot, Request
from api.modules.conversations.schemas import Rules

NOW = datetime(2026, 10, 21, 12, tzinfo=timezone.utc)
SCOPE = ComparisonScope(uuid4(), uuid4(), uuid4(), Decimal("1"))


class Source:
    def __init__(self, row):
        self.row = row

    def read(self, db, scope, *, as_of):
        return self.row


def evidence(**changes):
    return Comparison(
        **{
            "scope": SCOPE,
            "source_store_id": uuid4(),
            "source_product_id": uuid4(),
            "source_variant_id": uuid4(),
            "total_minor": 90000,
            "observed_at": NOW,
            "revision": "synthetic-public-catalog-1",
            "identity_verified": True,
            "condition_verified": True,
            "delivery_basis_verified": True,
            "quantity_eligible": True,
            "public_available": True,
            **changes,
        }
    )


def test_unknown_and_raw_observations_cannot_influence_price():
    assert load_comparison(None, SCOPE, now=NOW)["comparable_total_minor"] is None
    assert not load_comparison(None, SCOPE, now=NOW, source=Source({"total_minor": 1}))[
        "pricing_eligible"
    ]


def test_current_verified_public_price_retains_private_provenance():
    result = load_comparison(None, SCOPE, now=NOW, source=Source(evidence()))
    assert result["pricing_eligible"] and result["comparable_total_minor"] == 90000
    assert result["revision"] == "synthetic-public-catalog-1"


@pytest.mark.parametrize(
    "changes",
    [
        {"identity_verified": False},
        {"condition_verified": False},
        {"delivery_basis_verified": False},
        {"quantity_eligible": False},
        {"public_available": False},
        {"source_store_id": SCOPE.store_id},
        {"scope": replace(SCOPE, store_id=uuid4())},
        {"scope": replace(SCOPE, product_id=uuid4())},
        {"scope": replace(SCOPE, variant_id=uuid4())},
        {"scope": replace(SCOPE, base_quantity=Decimal("2"))},
        {"observed_at": NOW + timedelta(microseconds=1)},
        {"observed_at": NOW - MAX_AGE - timedelta(microseconds=1)},
    ],
)
def test_ineligible_comparisons_have_no_price_or_foreign_provenance(changes):
    result = load_comparison(None, SCOPE, now=NOW, source=Source(evidence(**changes)))
    assert not result["pricing_eligible"]
    assert result["comparable_total_minor"] is None
    assert result["source_store_id"] is None and result["revision"] is None


def test_freshness_boundary_is_inclusive():
    assert load_comparison(
        None, SCOPE, now=NOW, source=Source(evidence(observed_at=NOW - MAX_AGE))
    )["pricing_eligible"]


@pytest.mark.parametrize(
    "changes",
    [
        {"total_minor": True},
        {"total_minor": 1.5},
        {"total_minor": 0},
        {"revision": ""},
        {"revision": "x" * 101},
        {"observed_at": NOW.replace(tzinfo=None)},
        {"condition_verified": "true"},
        {"quantity_eligible": 1},
        {"source_store_id": "unverified"},
        {"public_available": "true"},
    ],
)
def test_malformed_provenance_rejected(changes):
    with pytest.raises(ValueError):
        evidence(**changes)


@pytest.mark.parametrize("price", [1, 50000, 90000, 100000, 110000, 9007199254740991])
def test_market_influence_stays_within_floor_and_public_output_hides_evidence(price):
    from dataclasses import asdict

    result = evaluate(
        Snapshot(100000, 80000, True, comparable_total_minor=price), Rules(), Request()
    )
    assert 80000 <= result.public.total_minor <= 100000
    assert "market_context" in result.public.reasons
    assert set(asdict(result.public)) == {
        "action",
        "total_minor",
        "reasons",
        "stock_secured",
    }
    # Even a very cheap listing can add at most 500bps of headroom allocation.
    baseline = evaluate(Snapshot(100000, 80000, True), Rules(), Request())
    assert abs(result.public.total_minor - baseline.public.total_minor) <= 500


def test_nonnegotiable_market_listing_cannot_create_discount():
    result = evaluate(
        Snapshot(100000, None, False, comparable_total_minor=1), Rules(), Request()
    )
    assert result.public.total_minor == 100000
    assert "market_context" not in result.public.reasons
