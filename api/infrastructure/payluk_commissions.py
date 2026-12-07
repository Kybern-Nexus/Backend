"""Reconcile actual merchant commission receipts, never initiate collection.

One budgeted authenticated GET; original sealed sale and exact canonical receipt
are rechecked under commerce locks before immutable accounting/proof commits.
No HTTP writer, default authority, release adapter or payout adapter is enabled.
"""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, text

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    StagingAPI,
    identifier,
    minor_units,
)
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_crypto import keyring, seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    historical_expected,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.telemetry import observed_async
from api.modules.commerce import finance_cases, refund_fees
from api.modules.commerce.allocation import item_commission
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.store.models.store_model import Store


def configure(config):
    provider = staging_config(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
    staging_config(config, "PAYLUK_STAGING_APPLY_ENABLED")
    keyring(config)
    return provider


def load(db, order_reference, config):
    order = db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.reference == order_reference)
    )
    if not order:
        raise CaptureNeedsReview()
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
        raise CaptureNeedsReview()
    expected = historical_expected(db, order.buyer_id, attempts[0].id, config=config)
    items = list(
        db.scalars(
            select(LedgerItem)
            .where(LedgerItem.attempt_id == attempts[0].id)
            .with_for_update()
        )
    )
    if (
        not items
        or sum(item.paid_merchandise_minor for item in items)
        != expected.merchandise_minor
    ):
        raise CaptureNeedsReview()
    return attempts[0], items[0], expected


def aad(row):
    return f"payluk:commission:v1:{row.id}:{row.attempt_id}:{row.merchant_id}:{row.provider_id}:{row.credential_scope}:{row.canonical_digest}"


class _ReceiptAuthority:
    """Transaction-scoped authority minted only after the canonical checks below."""

    def __init__(self, db, fact):
        self.db, self.fact = db, dict(fact)

    def verify(self, db, fact):
        return db is self.db and fact == self.fact


def apply_record(db, reference, requested_reference, record, config, now):
    configure(config)
    attempt, item, expected = load(db, reference, config)
    if not isinstance(record, CanonicalRecord) or not isinstance(record.data, dict):
        raise CaptureNeedsReview()
    data = record.data
    details = data.get("escrowDetails")
    # Correlation failures never adopt an account or freeze an unrelated order.
    if (
        not isinstance(details, dict)
        or details.get("paymentToken") != expected.token
        or data.get("reference") != requested_reference
        or data.get("transactionType") != "commission"
        or data.get("creditType") != "credit"
        or data.get("environment", provider_environment(config))
        != provider_environment(config)
        or (
            "merchantId" in data
            and (
                type(data["merchantId"]) is not int
                or data["merchantId"] != expected.merchant_id
            )
        )
        or data.get("customerId") is not None
        or ("escrowId" in details and details["escrowId"] != expected.escrow_id)
    ):
        raise CaptureNeedsReview()
    try:
        provider_id = identifier(data.get("id"))
        amount, fee = minor_units(data.get("amount")), minor_units(data.get("fee"))
        created = data.get("createdAt")
        if not isinstance(created, str) or len(created) > 40:
            raise ValueError()
        collected_at = datetime.fromisoformat(created)
        paid_at = datetime.fromisoformat(item.terms["commission_locked_at"])
        if collected_at.tzinfo is None or not paid_at <= collected_at <= now:
            raise ValueError()
        collected_at = collected_at.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        raise CaptureNeedsReview() from None
    raw = canonical(data).encode()
    if len(raw) > 262144:
        raise CaptureNeedsReview()
    digest = hashlib.sha256(raw).hexdigest()
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": f"payluk-commission:{config.PAYLUK_MERCHANT_ID}:{provider_id}"},
    )
    old = db.scalar(
        select(Observation).where(
            Observation.merchant_id == config.PAYLUK_MERCHANT_ID,
            Observation.provider_id == provider_id,
            Observation.canonical_digest == digest,
        )
    )
    prior_review = db.scalar(
        select(Observation.id)
        .where(Observation.attempt_id == attempt.id, Observation.state == "review")
        .limit(1)
    )
    from api.infrastructure.payluk_commission_updates import history_requires_review

    history_review = history_requires_review(db, config, provider_id)
    if old:
        if old.attempt_id != attempt.id or old.credential_scope != credential_scope(
            config
        ):
            raise CaptureNeedsReview()
        if history_review:
            from api.modules.commerce import rebates

            rebates.flag(
                db,
                provider_id,
                credential_scope(config),
                "commission_provider_history_requires_review",
            )
            finance_cases.open_case(
                db,
                "settlement",
                attempt.id,
                "commission_provider_history_requires_review",
                financial_hold=True,
                now=now,
            )
        return {
            "state": "review" if prior_review or history_review else old.state,
            "amount_minor": amount,
            "provider_write": False,
        }
    # Eligibility is locked on the paid sale, not reevaluated from mutable account state.
    frozen = attempt.settled_terms if isinstance(attempt.settled_terms, dict) else {}
    paid_lines = frozen.get("items", [])
    waiver_rebate = bool(
        item.commission_minor == 0
        and amount > 0
        and isinstance(paid_lines, list)
        and paid_lines
        and all(
            isinstance(line, dict)
            and type(line.get("commission_basis_points")) is int
            and line.get("commission_basis_points") == 0
            and type(line.get("commission_minor")) is int
            and line.get("commission_minor") == 0
            for line in paid_lines
        )
        and amount == item_commission(expected.merchandise_minor, waiver_eligible=False)
    )

    reason = None
    if data.get("currency") != "NGN" or fee or data.get("status") != "success":
        reason = "commission_canonical_outcome_requires_review"
    elif not waiver_rebate and (not amount or amount != item.commission_minor):
        reason = "commission_does_not_match_locked_sale"
    elif (
        "amount" in details
        and minor_units(details["amount"]) != expected.merchandise_minor
    ):
        reason = "commission_original_amount_mismatch"
    elif history_review:
        reason = "commission_provider_history_requires_review"
    elif prior_review:
        reason = "commission_prior_observation_requires_review"
    if reason is None:
        from api.modules.commerce.orchestration_models import FinanceCase

        if db.scalar(
            select(FinanceCase.id)
            .where(
                FinanceCase.target_kind == "settlement",
                FinanceCase.target_id == attempt.id,
                FinanceCase.financial_hold.is_(True),
            )
            .limit(1)
        ):
            reason = "commission_prior_financial_hold"
    collection = None
    if reason is None and not waiver_rebate:
        fact = {
            "provider": "payluk",
            "item_id": str(item.id),
            "reference": f"payluk:{provider_environment(config)}:{config.PAYLUK_MERCHANT_ID}:{provider_id}",
            "amount_minor": amount,
            "collected_at": collected_at,
            "credential_scope": credential_scope(config),
            "provider_reference": requested_reference,
        }
        from fastapi import HTTPException

        try:
            with db.begin_nested():
                collection = refund_fees.record_collection(
                    db, fact, authority=_ReceiptAuthority(db, fact), now=now
                )
        except (HTTPException, ValueError):
            reason = "commission_collection_conflict"
    if reason:
        finance_cases.open_case(
            db, "settlement", attempt.id, reason, financial_hold=True, now=now
        )
    observation = Observation(
        id=uuid4(),
        attempt_id=attempt.id,
        collection_id=collection.id if collection else None,
        merchant_id=config.PAYLUK_MERCHANT_ID,
        provider_id=provider_id,
        credential_scope=credential_scope(config),
        canonical_digest=digest,
        state="review" if reason else "waiver_due" if waiver_rebate else "recorded",
        reason=reason,
        observed_at=now,
    )
    observation.encrypted_record = seal(raw, aad(observation), config)
    db.add(observation)
    db.flush()
    from api.modules.commerce import rebates

    if reason:
        rebates.flag(db, provider_id, credential_scope(config), reason)
    elif waiver_rebate:
        from api.modules.commerce.rebate_models import CommissionRebate

        order = db.get(CheckoutOrder, attempt.order_id)
        store = db.get(Store, order.store_id)
        existing = db.scalar(
            select(CommissionRebate).where(
                CommissionRebate.credential_scope == credential_scope(config),
                CommissionRebate.merchant_id == config.PAYLUK_MERCHANT_ID,
                CommissionRebate.provider_id == provider_id,
            )
        )
        if existing is None:
            db.add(
                CommissionRebate(
                    observation_id=observation.id,
                    attempt_id=attempt.id,
                    merchant_user_id=store.owner_id,
                    store_id=store.id,
                    merchant_id=config.PAYLUK_MERCHANT_ID,
                    provider_id=provider_id,
                    credential_scope=credential_scope(config),
                    amount_minor=amount,
                    state="pending",
                    created_at=now,
                )
            )
            db.flush()
    return {
        "state": observation.state,
        "amount_minor": amount,
        "waived_commission_minor": amount if waiver_rebate else 0,
        "provider_write": False,
    }


@observed_async("payluk.commission.reconcile")
async def reconcile(
    factory, order_reference, transaction_reference, *, config, api=None, now=None
):
    provider = configure(config)
    started = now or utcnow()
    if not isinstance(order_reference, str) or not 1 <= len(order_reference) <= 32:
        raise CaptureNeedsReview()
    # Match StagingAPI.transaction's safe, exact filtered reference contract.
    import re

    if not isinstance(transaction_reference, str) or not re.fullmatch(
        r"[a-zA-Z0-9_.:-]{1,100}", transaction_reference
    ):
        raise CaptureNeedsReview()
    with factory.begin() as db:
        load(db, order_reference, config)
        lease, due = budget.reserve(db, config, now=started)
    if lease is None:
        return {
            "state": "deferred",
            "retry_at": due.isoformat(),
            "provider_write": False,
        }
    owned = api is None
    api = api or StagingAPI(provider)
    retry_after = 0
    try:
        import asyncio

        record = await asyncio.wait_for(
            api.transaction(transaction_reference),
            config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
        )
    except PaylukAPIUnavailable as exc:
        retry_after = exc.retry_after
        raise
    except TimeoutError:
        retry_after = 60
        raise PaylukAPIUnavailable() from None
    finally:
        try:
            budget.release(
                factory, config, lease, retry_after=retry_after, now=now or utcnow()
            )
        finally:
            if owned:
                await api.close()
    with factory.begin() as db:
        return apply_record(
            db, order_reference, transaction_reference, record, config, now or utcnow()
        )
