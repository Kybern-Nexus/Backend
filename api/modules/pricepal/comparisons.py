"""Trusted comparison consumer; public listing observations alone are insufficient.

Sources are internal local projections, not buyer claims or arbitrary URLs. The
producer must verify identity, condition, selected quantity and a common delivery
basis. Prices are merchandise totals for the exact scoped base quantity, NGN.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID
from sqlalchemy.orm import Session
from api.modules.catalog.precision import decimal_quantity
from .engine import money

MAX_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class ComparisonScope:
    store_id: UUID
    product_id: UUID
    variant_id: UUID
    base_quantity: Decimal
    currency: str = "NGN"

    def __post_init__(self):
        if not all(
            isinstance(v, UUID)
            for v in (self.store_id, self.product_id, self.variant_id)
        ):
            raise ValueError("Comparison requires a scoped selection")
        if (
            not isinstance(self.base_quantity, Decimal)
            or decimal_quantity(self.base_quantity) <= 0
        ):
            raise ValueError("Comparison requires exact validated base quantity")
        if self.currency != "NGN":
            raise ValueError("Unsupported comparison currency")


@dataclass(frozen=True)
class Comparison:
    scope: ComparisonScope
    source_store_id: UUID
    source_product_id: UUID
    source_variant_id: UUID
    total_minor: int
    observed_at: datetime
    revision: str
    identity_verified: bool
    condition_verified: bool
    delivery_basis_verified: bool
    quantity_eligible: bool
    public_available: bool

    def __post_init__(self):
        if not isinstance(self.scope, ComparisonScope):
            raise ValueError("Comparison scope is required")
        if not all(
            isinstance(v, UUID)
            for v in (
                self.source_store_id,
                self.source_product_id,
                self.source_variant_id,
            )
        ):
            raise ValueError("Comparison source identity is required")
        money(self.total_minor)
        if (
            not isinstance(self.observed_at, datetime)
            or self.observed_at.utcoffset() is None
        ):
            raise ValueError("Comparison requires an aware observation time")
        if (
            not isinstance(self.revision, str)
            or not self.revision.strip()
            or len(self.revision) > 100
        ):
            raise ValueError("Comparison requires provenance")
        if any(
            type(v) is not bool
            for v in (
                self.identity_verified,
                self.condition_verified,
                self.delivery_basis_verified,
                self.quantity_eligible,
                self.public_available,
            )
        ):
            raise ValueError("Comparison verification flags must be explicit")


class ComparisonSource(Protocol):
    def read(
        self, db: Session, scope: ComparisonScope, *, as_of: datetime
    ) -> Comparison | None:
        """Read verified current public-catalog evidence locally, without network IO."""
        ...


class UnavailableComparison:
    def read(self, db: Session, scope: ComparisonScope, *, as_of: datetime) -> None:
        return None


UNAVAILABLE = UnavailableComparison()


def load_comparison(db, scope, *, now, source: ComparisonSource = UNAVAILABLE):
    row = source.read(db, scope, as_of=now)
    reason = None
    if row is None:
        reason = "source_unavailable"
    elif not isinstance(row, Comparison):
        reason = "invalid_source_result"
    elif row.scope != scope:
        reason = "scope_mismatch"
    elif row.source_store_id == scope.store_id:
        reason = "own_store"
    elif row.observed_at > now or now - row.observed_at > MAX_AGE:
        reason = "outside_freshness_window"
    elif not row.public_available:
        reason = "source_unavailable"
    elif not all(
        (
            row.identity_verified,
            row.condition_verified,
            row.delivery_basis_verified,
            row.quantity_eligible,
        )
    ):
        reason = "unverified_equivalence"
    available = reason is None
    return {
        "version": "verified-comparison-v1",
        "pricing_eligible": available,
        "unavailable_reason": reason,
        "comparable_total_minor": row.total_minor if available else None,
        "source_store_id": str(row.source_store_id) if available else None,
        "source_product_id": str(row.source_product_id) if available else None,
        "source_variant_id": str(row.source_variant_id) if available else None,
        "revision": row.revision if available else None,
        "observed_at": row.observed_at.isoformat() if available else None,
    }
