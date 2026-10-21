"""Internal commerce port. Never accepts purchase claims from HTTP or chat.

A complete aggregate covers this buyer/store's lifetime qualifying orders:
verified paid and fulfilled, not cancelled, fully refunded or under open dispute.
The future commerce adapter must read its local authoritative ledger in the same
transaction. It must not perform network calls while negotiation locks are held.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID
from sqlalchemy.orm import Session

MAX_AGE = timedelta(minutes=15)
MAX_COUNT = 1_000_000_000


@dataclass(frozen=True)
class PurchaseScope:
    store_id: UUID
    buyer_id: UUID

    def __post_init__(self):
        if not all(isinstance(value, UUID) for value in (self.store_id, self.buyer_id)):
            raise ValueError("Purchase scope requires internal UUIDs")


@dataclass(frozen=True)
class PurchaseHistory:
    scope: PurchaseScope
    observed_at: datetime
    complete: bool = False
    completed_count: int | None = None
    revision: str | None = None

    def __post_init__(self):
        if not isinstance(self.scope, PurchaseScope):
            raise ValueError("Purchase history requires a validated scope")
        if (
            not isinstance(self.observed_at, datetime)
            or self.observed_at.utcoffset() is None
        ):
            raise ValueError("Purchase history requires an aware observation time")
        if type(self.complete) is not bool:
            raise ValueError("Coverage must be explicit")
        if self.complete:
            if (
                type(self.completed_count) is not int
                or not 0 <= self.completed_count <= MAX_COUNT
            ):
                raise ValueError("Complete history requires an exact bounded count")
            if (
                not isinstance(self.revision, str)
                or not self.revision.strip()
                or len(self.revision) > 100
            ):
                raise ValueError("Complete history requires ledger provenance")
        elif self.completed_count is not None or self.revision is not None:
            raise ValueError("Incomplete history cannot establish customer eligibility")


class PurchaseHistorySource(Protocol):
    def read(
        self, db: Session, scope: PurchaseScope, *, as_of: datetime
    ) -> PurchaseHistory:
        """Return a lifetime aggregate from the local commerce ledger."""
        ...


class UnavailablePurchaseHistory:
    def read(
        self, db: Session, scope: PurchaseScope, *, as_of: datetime
    ) -> PurchaseHistory:
        return PurchaseHistory(scope=scope, observed_at=as_of)


UNAVAILABLE = UnavailablePurchaseHistory()


def load_purchases(db, scope, *, now, source: PurchaseHistorySource = UNAVAILABLE):
    """Validate the internal adapter output; unavailable evidence stays unknown.

    Operational adapter errors propagate and roll back, rather than silently
    approving a price with incomplete authoritative state.
    """
    history = source.read(db, scope, as_of=now)
    reason = None
    if not isinstance(history, PurchaseHistory):
        reason = "invalid_source_result"
    elif history.scope != scope:
        reason = "scope_mismatch"
    elif history.observed_at > now or now - history.observed_at > MAX_AGE:
        reason = "outside_freshness_window"
    elif not history.complete:
        reason = "source_unavailable"
    available = reason is None
    count = history.completed_count if available else None
    return {
        "version": "purchase-history-v1",
        "store_id": str(scope.store_id),
        "buyer_id": str(scope.buyer_id),
        "purchase_history_available": available,
        "completed_purchases": count,
        "unavailable_reason": reason,
        "source": "local_commerce_ledger" if available else None,
        "revision": history.revision if available else None,
        "observed_at": history.observed_at.isoformat() if available else None,
    }
