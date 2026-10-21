"""Strict provenance/scope/freshness contract; no invented paid commerce data."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from api.modules.pricepal.purchases import (
    PurchaseScope,
    PurchaseHistory,
    load_purchases,
    MAX_AGE,
)

NOW = datetime(2026, 10, 21, 12, tzinfo=timezone.utc)
SCOPE = PurchaseScope(uuid4(), uuid4())


class Source:
    def __init__(self, result):
        self.result = result

    def read(self, db, scope, *, as_of):
        return self.result


def complete(count=0, **changes):
    return PurchaseHistory(
        **{
            "scope": SCOPE,
            "observed_at": NOW,
            "complete": True,
            "completed_count": count,
            "revision": "synthetic-ledger-17",
            **changes,
        }
    )


def test_missing_source_is_unknown_not_verified_zero():
    result = load_purchases(None, SCOPE, now=NOW)
    assert result["completed_purchases"] is None
    assert not result["purchase_history_available"]
    assert result["unavailable_reason"] == "source_unavailable"
    assert result["revision"] is None


@pytest.mark.parametrize("count", [0, 1, 2, 999])
def test_complete_current_same_scope_count_preserves_provenance(count):
    result = load_purchases(None, SCOPE, now=NOW, source=Source(complete(count)))
    assert result["completed_purchases"] == count
    assert result["purchase_history_available"]
    assert result["revision"] == "synthetic-ledger-17"


@pytest.mark.parametrize(
    "changes",
    [
        {"scope": PurchaseScope(uuid4(), SCOPE.buyer_id)},
        {"scope": PurchaseScope(SCOPE.store_id, uuid4())},
        {"observed_at": NOW + timedelta(microseconds=1)},
        {"observed_at": NOW - MAX_AGE - timedelta(microseconds=1)},
    ],
)
def test_wrong_scope_stale_or_future_data_cannot_establish_eligibility(changes):
    result = load_purchases(None, SCOPE, now=NOW, source=Source(complete(**changes)))
    assert result["completed_purchases"] is None
    assert not result["purchase_history_available"]
    assert result["revision"] is None and result["observed_at"] is None


def test_freshness_boundary_is_inclusive_and_untyped_results_are_unknown():
    result = load_purchases(
        None, SCOPE, now=NOW, source=Source(complete(observed_at=NOW - MAX_AGE))
    )
    assert result["purchase_history_available"]
    for invalid in ({"completed_count": 0}, None, 0):
        result = load_purchases(None, SCOPE, now=NOW, source=Source(invalid))
        assert result["unavailable_reason"] == "invalid_source_result"


@pytest.mark.parametrize(
    "changes",
    [
        {"completed_count": True},
        {"completed_count": -1},
        {"completed_count": 1.0},
        {"completed_count": "2"},
        {"completed_count": 1_000_000_001},
        {"revision": ""},
        {"revision": "x" * 101},
        {"revision": None},
        {"observed_at": NOW.replace(tzinfo=None)},
        {"complete": "true"},
        {"complete": False},
        {"scope": str(uuid4())},
    ],
)
def test_invalid_evidence_is_rejected_at_construction(changes):
    with pytest.raises(ValueError):
        complete(**changes)


def test_operational_source_errors_propagate():
    class Broken:
        def read(self, db, scope, *, as_of):
            raise RuntimeError("synthetic ledger unavailable")

    with pytest.raises(RuntimeError):
        load_purchases(None, SCOPE, now=NOW, source=Broken())
