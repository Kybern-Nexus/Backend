"""Waiver liabilities are private merchant facts, not proof of provider payment."""

from sqlalchemy import func, select

from .rebate_models import CommissionRebate


def summary(db, user_id, *, merchant_id, environment):
    from api.infrastructure.payluk_order_models import PaylukOrderBinding

    totals = dict(
        db.execute(
            select(CommissionRebate.state, func.sum(CommissionRebate.amount_minor))
            .join(
                PaylukOrderBinding,
                PaylukOrderBinding.attempt_id == CommissionRebate.attempt_id,
            )
            .where(
                CommissionRebate.merchant_user_id == user_id,
                CommissionRebate.merchant_id == merchant_id,
                PaylukOrderBinding.environment == environment,
            )
            .group_by(CommissionRebate.state)
        ).all()
    )
    return {
        "pending_minor": str(totals.get("pending", 0)),
        "review_minor": str(totals.get("review", 0)),
        "automatic_payment_enabled": False,
        "currency": "NGN",
    }


def flag(db, provider_id, scope, reason):
    for row in db.scalars(
        select(CommissionRebate)
        .where(
            CommissionRebate.provider_id == provider_id,
            CommissionRebate.credential_scope == scope,
        )
        .with_for_update()
    ):
        row.state, row.reason = "review", reason
