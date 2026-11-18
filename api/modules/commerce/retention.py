"""Bounded cleanup of expired, never-funded checkout data only."""

from datetime import timedelta
from sqlalchemy import select, delete, exists
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from .models import CheckoutReview
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt
from .store_credit_models import StoreCreditUse
from api.infrastructure.payluk_sandbox_models import PaylukSandboxCheckout


@observed("checkout.retention")
def cleanup(db, *, retention_days=30, limit=100, now=None, dry_run=True):
    if not 1 <= retention_days <= 365 or not 1 <= limit <= 1000:
        raise ValueError("Use bounded retention days and batch size")
    cutoff = (now or utcnow()) - timedelta(days=retention_days)
    # Explicit never-funded states. Future paid/ledger retention must use its own
    # rules; foreign-key references additionally prevent accidental deletion.
    orders = list(
        db.scalars(
            select(CheckoutOrder.id)
            .where(
                CheckoutOrder.expires_at <= cutoff,
                CheckoutOrder.status.in_(["unpaid", "expired", "cancelled"]),
                ~exists().where(PaymentAttempt.order_id == CheckoutOrder.id),
                ~exists().where(StoreCreditUse.order_id == CheckoutOrder.id),
                ~exists().where(PaylukSandboxCheckout.order_id == CheckoutOrder.id),
            )
            .order_by(CheckoutOrder.expires_at, CheckoutOrder.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    if not dry_run and orders:
        db.execute(delete(CheckoutOrder).where(CheckoutOrder.id.in_(orders)))
    retained = exists().where(CheckoutOrder.review_id == CheckoutReview.id)
    # In preview mode exclude orders selected for cleanup so preview and apply
    # have identical bounded counts in an otherwise unchanged database.
    if dry_run and orders:
        retained = exists().where(
            CheckoutOrder.review_id == CheckoutReview.id,
            CheckoutOrder.id.not_in(orders),
        )
    reviews = list(
        db.scalars(
            select(CheckoutReview.id)
            .where(
                CheckoutReview.expires_at <= cutoff,
                ~retained,
            )
            .order_by(CheckoutReview.expires_at, CheckoutReview.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    if not dry_run and reviews:
        # Financial estimates cascade through the review, deliberately using
        # the existing parent cleanup path rather than bypassing immutability.
        db.execute(delete(CheckoutReview).where(CheckoutReview.id.in_(reviews)))
    return {
        "dry_run": dry_run,
        "cutoff": cutoff.isoformat(),
        "unpaid_orders": len(orders),
        "reviews": len(reviews),
        "batch_limit": limit,
    }
