"""Buyer completion reflects remaining goods and resolved refund quantities, not payouts."""

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow

from .after_sales_models import AfterSaleSettlement, RefundOperation
from .after_sales_settlement import retired
from .coverage import LocalCoverage
from .dispute_models import DisputeCase, DisputeItem
from .ledger_models import LedgerItem


def project(db, order, tracking, cases):
    if order.status != "paid":
        return None
    pending = bool(
        tracking and tracking["cancellation_summary"]["refund_execution_pending"]
    )
    review = any(c["financial_review_required"] for c in cases["cases"])
    unresolved_cases = (
        db.scalar(
            select(DisputeItem.item_id)
            .join(DisputeCase, DisputeCase.id == DisputeItem.case_id)
            .where(
                DisputeCase.order_id == order.id,
                ~select(AfterSaleSettlement.id)
                .where(
                    AfterSaleSettlement.source_kind == "dispute",
                    AfterSaleSettlement.source_id == DisputeItem.case_id,
                    AfterSaleSettlement.item_id == DisputeItem.item_id,
                )
                .exists(),
            )
            .limit(1)
        )
        is not None
    )
    operations = list(
        db.scalars(select(RefundOperation).where(RefundOperation.order_id == order.id))
    )
    review = review or any(
        r.state in {"failed", "unknown", "needs_review"} for r in operations
    )
    pending = pending or any(
        r.state not in {"succeeded", "cancelled"} for r in operations
    )
    items = list(db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id)))
    done = bool(items) and not (pending or review or unresolved_cases)
    all_refunded = bool(items)
    for item in items:
        returned = retired(db, item.id)
        all_refunded = all_refunded and returned == item.quantity
        coverage = LocalCoverage().read(db, item, now=utcnow())
        done = (
            done
            and coverage.complete
            and coverage.confirmed_releasable + returned == item.quantity
        )
    return {
        "complete": bool(done),
        "all_items_refunded": bool(done and all_refunded),
        "refund_pending": pending,
        "review_required": review,
    }
