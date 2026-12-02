"""Eligibility to finance an approved shortfall, never permission to settle it."""

from sqlalchemy import select

from . import ledger
from .dispute_models import DisputeItem
from .ledger_models import LedgerJournal
from .orchestration_models import FinanceCase
from .payment_models import PaymentAttempt, PaymentRecovery
from .payout_models import PayoutRequest


def eligible(db, order, case, view, blockers):
    # Return prerequisites and human/support decisions cannot be waived by money.
    if (
        set(blockers) != {"financial_review_required"}
        or view["support_requested"]
        or order.status != "paid"
    ):
        return False
    human, agreement = view["human_decision"], view["resolution"]
    outcomes = (
        human["outcomes"].values()
        if human and human["state"] == "decision_ready"
        else (
            [agreement["outcome"]]
            if agreement and agreement["state"] == "agreed_pending_execution"
            else []
        )
    )
    if not outcomes or any(outcome != "refund_without_return" for outcome in outcomes):
        return False
    lines = list(db.scalars(select(DisputeItem).where(DisputeItem.case_id == case.id)))
    if not lines or not any(line.shortfall_minor > 0 for line in lines):
        return False
    if any(
        line.held_minor < 0
        or line.shortfall_minor < 0
        or line.required_hold_minor != line.held_minor + line.shortfall_minor
        or any(value < 0 for value in ledger.item_balances(db, line.item_id).values())
        for line in lines
    ):
        return False
    from api.infrastructure.payluk_order_models import PaylukOrderBinding

    attempts = list(
        db.scalars(
            select(PaymentAttempt)
            .join(PaylukOrderBinding)
            .where(
                PaymentAttempt.order_id == order.id,
                PaymentAttempt.provider == "payluk",
                PaymentAttempt.state == "confirmed",
            )
        )
    )
    if len(attempts) != 1:
        return False
    attempt = attempts[0]
    terms = attempt.settled_terms or {}
    journal = db.scalar(
        select(LedgerJournal).where(
            LedgerJournal.attempt_id == attempt.id,
            LedgerJournal.kind == "sale_allocation",
            LedgerJournal.sealed.is_(True),
        )
    )
    if (
        terms.get("authority") != "confirmed_payment"
        or not journal
        or journal.amount_minor != terms.get("payable_total_minor")
        or db.scalar(
            select(PaymentRecovery.attempt_id).where(
                PaymentRecovery.attempt_id == attempt.id,
                PaymentRecovery.state == "open",
            )
        )
    ):
        return False
    if db.scalar(
        select(FinanceCase.id)
        .where(
            FinanceCase.store_id == order.store_id, FinanceCase.financial_hold.is_(True)
        )
        .limit(1)
    ):
        return False
    if db.scalar(
        select(PayoutRequest.id)
        .where(
            PayoutRequest.store_id == order.store_id,
            PayoutRequest.reconciliation_required.is_(True),
        )
        .limit(1)
    ):
        return False
    from .commission_safety import pending

    if pending(db, store_id=order.store_id):
        return False
    from .refund_supplements import case_cash_hold

    if case_cash_hold(db, case.id):
        return False
    return True
