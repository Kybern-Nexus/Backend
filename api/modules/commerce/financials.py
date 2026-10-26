"""Capture private review estimates; unknown provider facts never become zero."""

import hashlib
import json
from .allocation import COMMISSION_POLICY, item_commission
from .benefits import merchant_status
from .financial_models import CheckoutFinancialTerms

POLICY = "checkout-financial-review-v1"
KNOWN_BENEFIT_STATES = {
    "not_on_verified_waitlist",
    "not_eligible",
    "waiver_active",
    "waiver_expired",
}


def capture(db, review, merchant_id, *, at):
    """Called once in checkout preparation's transaction, not replay/read paths.

    Promotion usage is server-derived and frozen in the buyer review.
    Future paid-order creation must revalidate selections AND evaluate benefit
    eligibility at confirmed payment time; this is not the locked commission.
    """
    benefit = merchant_status(db, merchant_id, at=at)
    known = benefit["status"] in KNOWN_BENEFIT_STATES
    waiver = benefit["waiver_active"]
    rate = (0 if waiver else 300) if known else None
    items = [
        {
            "line_key": item["key"],
            "quantity": item["quantity"],
            "commission_basis_minor": item.get(
                "agreed_total_minor", item["total_minor"]
            ),
            "merchant_discount_minor": item.get("discount_minor", 0),
            "paid_merchandise_minor": item["total_minor"],
            "commission_estimate_minor": item_commission(
                item.get("agreed_total_minor", item["total_minor"]),
                waiver_eligible=waiver,
            )
            if known
            else None,
            "provider_fee_minor": None,
        }
        for item in sorted(review.snapshot["items"], key=lambda item: item["key"])
    ]
    terms = {
        "authority": "review_only",
        "evaluated_at": at.isoformat(),
        "commission_policy": COMMISSION_POLICY,
        "commission_basis_points_estimate": rate,
        "benefit_policy": benefit["policy"],
        "benefit_status_at_review": benefit["status"],
        "benefit_expires_at": benefit["waiver_ends_at"].isoformat()
        if benefit["waiver_ends_at"]
        else None,
        "commission_locked_at": None,
        "promotion_status": "review_only_pending_fees"
        if review.snapshot.get("promotion")
        else "not_applied",
        "items": items,
        "merchandise_paid_minor": review.snapshot["merchandise_subtotal_minor"],
        "delivery_allocation": review.snapshot.get("delivery_allocation"),
        "fulfilment_fee_minor": review.snapshot["fulfilment_fee_minor"],
        "provider_charges_minor": None,
        "taxes_minor": None,
        "seller_net_minor": None,
        "payable_total_minor": None,
        "payment_ready": False,
    }
    digest = hashlib.sha256(
        json.dumps(
            review.snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    row = CheckoutFinancialTerms(
        review_id=review.id,
        policy=POLICY,
        review_digest=digest,
        terms=terms,
        created_at=at,
    )
    db.add(row)
    db.flush()
    return row
