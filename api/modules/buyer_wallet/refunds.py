"""Approved full-escrow refunds. Partial/released escrows require provider acceptance.

Every external write has a committed fence. Unknown writes are inspected, never
blindly retried. Voluntary-refund deductions require purchase disclosure and exact buyer consent.
Legacy and seller-fault fee obligations remain distinct.
"""

from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import minor_units
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    historical_expected,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.telemetry import observed_async
from api.modules.commerce import refund_fees, refund_plans
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

from . import contracts, service
from .models import WalletCredit, WalletRefund
from .provider import WalletAPI
from .runner import configure

RUN = "buyer_wallet.refund"


def prepare(db, order, config):
    """Called under the existing order lock. Bank details are irrelevant here."""
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return False
    bindings = list(
        db.scalars(
            select(PaylukOrderBinding)
            .join(PaymentAttempt, PaymentAttempt.id == PaylukOrderBinding.attempt_id)
            .where(
                PaymentAttempt.order_id == order.id,
                PaymentAttempt.state == "confirmed",
                PaymentAttempt.provider == "payluk",
            )
        )
    )
    if not bindings:
        return False
    if len(bindings) != 1:
        raise ValueError("Refund payment binding is ambiguous")
    configure(config)
    binding = bindings[0]
    for plan in refund_plans.all_sources(db, order):
        if (
            not (plan["eligible"] or plan.get("seller_funding_eligible"))
            or not plan["amount_minor"]
        ):
            continue
        if db.scalar(
            select(WalletRefund.id).where(
                WalletRefund.source_kind == plan["source_kind"],
                WalletRefund.source_id == UUID(plan["source_id"]),
            )
        ):
            continue
        from api.modules.commerce.after_sales_models import RefundOperation

        if db.scalar(
            select(RefundOperation.id).where(
                RefundOperation.source_kind == plan["source_kind"],
                RefundOperation.source_id == UUID(plan["source_id"]),
                RefundOperation.state != "cancelled",
            )
        ):
            continue
        if plan.get("deductions_minor") and not refund_fees.acknowledged(
            db, order, plan
        ):
            continue
        row = WalletRefund(
            id=uuid4(),
            reference="MR" + uuid4().hex[:28],
            order_id=order.id,
            attempt_id=binding.attempt_id,
            buyer_id=order.buyer_id,
            source_kind=plan["source_kind"],
            source_id=UUID(plan["source_id"]),
            source_version=plan["version"],
            plan=plan,
            expected_minor=plan["amount_minor"],
            credential_scope=binding.credential_scope,
            context_digest=binding.context_digest,
            phase="inspect",
            state="queued",
        )
        db.add(row)
        db.flush()
        row.event_id = jobs.enqueue(db, RUN, {"refund_id": row.id}).id
    return True


def wake(db, row, *, delay_seconds=60):
    row.next_at = utcnow() + timedelta(seconds=delay_seconds)
    # A sweep recovers a committed claim even if this deadline is lost/dead.
    jobs.schedule(db, RUN, {"refund_id": row.id}, row.next_at)


def sweep(db, config, *, now=None, limit=25):
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return 0
    now = now or utcnow()
    rows = list(
        db.scalars(
            select(WalletRefund)
            .where(
                WalletRefund.state.in_({"queued", "reading", "submitting", "unknown"}),
                WalletRefund.credential_scope == credential_scope(config),
                WalletRefund.next_at <= now,
                WalletRefund.lease_until.is_(None) | (WalletRefund.lease_until <= now),
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        if row.attempts >= 116:
            row.state, row.reason = "review", "recovery_exhausted"
            continue
        event = db.get(OutboxEvent, row.event_id) if row.event_id else None
        if not event or event.status not in {"pending", "published"}:
            row.event_id = jobs.enqueue(db, RUN, {"refund_id": row.id}).id
    return len(rows)


@observed_async("buyer_wallet.refund")
async def run(factory, ident, config, *, api=None):
    provider_config = configure(config)
    now = utcnow()
    with factory.begin() as db:
        stub = db.get(WalletRefund, ident)
        if not stub:
            return
        buyer_id, attempt_id = stub.buyer_id, stub.attempt_id
        service.owner(db, stub.buyer_id, historical=True)
        expected = historical_expected(
            db, stub.buyer_id, stub.attempt_id, config=config
        )
        row = db.get(WalletRefund, ident, populate_existing=True)
        if (
            row.state in {"review", "partial", "credited"}
            or row.lease_until
            and row.lease_until > now
        ):
            return
        if row.attempts >= 116:
            row.state, row.reason = "review", "recovery_exhausted"
            return
        plan = refund_plans.scope(
            db, db.get(CheckoutOrder, row.order_id), row.source_kind, row.source_id
        )
        if (
            not (plan["eligible"] or plan.get("seller_funding_eligible"))
            or plan["version"] != row.source_version
            or plan != row.plan
        ):
            row.state, row.reason = "review", "approved_refund_changed"
            return
        binding = db.get(PaylukOrderBinding, row.attempt_id)
        if (
            row.credential_scope != credential_scope(config)
            or row.context_digest != binding.context_digest
        ):
            row.state, row.reason = "review", "payment_binding_changed"
            return
        if plan.get("deductions_minor") and not refund_fees.acknowledged(
            db, db.get(CheckoutOrder, row.order_id), plan
        ):
            row.state, row.reason = "review", "refund_fee_confirmation_required"
            return
        gross = plan.get("gross_minor", row.expected_minor)
        total_escrow_minor = expected.merchandise_minor + expected.delivery_minor
        if not 0 < gross <= total_escrow_minor:
            row.state, row.reason = "review", "partial_refund_contract_required"
            return
        is_partial = gross < total_escrow_minor
        pool_minor = expected.merchandise_minor - expected.seller_fee_minor
        buyer_split_minor = min(row.expected_minor, pool_minor)
        seller_split_minor = pool_minor - buyer_split_minor
        delivery_refundable = any(
            item.get("delivery_minor", 0) > 0 for item in plan.get("items", [])
        )
        uncertain = row.state in {"unknown", "submitting"}
        action = "inspect" if uncertain else row.phase
        lease, due = budget.reserve(db, config, now=now)
        if not lease:
            row.next_at = due
            wake(db, row)
            return
        claim = uuid4()
        row.claim_id, row.lease_until = (
            claim,
            now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS),
        )
        row.attempts += 1
        writing = action in {"buyer_dispute", "seller_response", "resolve"}
        row.state = "submitting" if writing else "reading"
        row.next_at = row.lease_until
        wake(db, row)
        buyer_binding = binding.buyer_binding_id
        credit_page, candidate_reference = row.credit_page, row.candidate_reference
    client = api or WalletAPI(provider_config)
    data, error = None, None
    try:
        if action == "inspect":
            data = (
                await client.escrow(expected.token, customer_id=expected.seller_id)
            ).data
        elif action in {"buyer_dispute", "seller_response"}:
            await client.dispute(
                expected.token,
                expected.buyer_id if action == "buyer_dispute" else expected.seller_id,
            )
            data = {}
        elif action == "resolve":
            if is_partial:
                await client.refund(
                    expected.escrow_id,
                    status="SPLIT",
                    resolution="Approved MartsPlaza partial order refund",
                    seller_amount_minor=seller_split_minor,
                    buyer_amount_minor=buyer_split_minor,
                    additional_fee_refundable=delivery_refundable,
                )
            else:
                await client.refund(expected.escrow_id)
            data = {}
        elif action == "credit":
            data = await client.history_page(expected.buyer_id, credit_page)
        elif action == "confirm_credit":
            data = await client.history(expected.buyer_id, candidate_reference)
        elif action == "released_credit":
            data = (
                await client.escrow_credit(
                    expected.token,
                    customer_id=expected.seller_id,
                    created_at=expected.created_at,
                )
            ).data
    except Exception as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        budget.release(
            factory, config, lease, retry_after=getattr(error, "retry_after", 0)
        )
    with factory.begin() as db:
        service.owner(db, buyer_id, historical=True)
        historical_expected(db, buyer_id, attempt_id, config=config)
        row = db.get(WalletRefund, ident, populate_existing=True)
        if row.claim_id != claim:
            return
        row.claim_id = row.lease_until = None
        if error:
            row.state = "unknown" if writing or uncertain else "queued"
            if isinstance(error, ValueError):
                row.state, row.reason = "review", "provider_correlation_required"
            wake(db, row)
            return
        service.retain_observation(db, row, action, data, config)
        try:
            if action == "inspect":
                if (
                    data.get("id") != expected.escrow_id
                    or data.get("paymentToken") != expected.token
                    or data.get("isSeller") is not True
                    or data.get("whoPays") != "seller"
                    or data.get("settlementType") != "STANDARD"
                    or type(data.get("totalQuantity")) is not int
                    or data["totalQuantity"] != 1
                    or data.get("buyerId", expected.buyer_id) != expected.buyer_id
                    or data.get("sellerId", expected.seller_id) != expected.seller_id
                    or data.get("environment", expected.environment)
                    != expected.environment
                    or (
                        "merchantId" in data
                        and (
                            type(data["merchantId"]) is not int
                            or data["merchantId"] != config.PAYLUK_MERCHANT_ID
                        )
                    )
                    or minor_units(data.get("amount")) != expected.merchandise_minor
                    or minor_units(data.get("additionalFee")) != expected.delivery_minor
                    or minor_units(data.get("fee")) != expected.seller_fee_minor
                ):
                    raise ValueError()
                phase = {
                    "ONGOING": "buyer_dispute",
                    "DISPUTED": "seller_response",
                    "INVESTIGATING": "resolve",
                    "REFUNDED": "credit",
                    "SPLIT": "credit",
                    "COMPLETED": "released_credit",
                }.get(data.get("status"))
                if not phase:
                    raise ValueError()
                if plan.get("seller_funding_eligible") and phase != "released_credit":
                    row.state, row.reason = "review", "closed_release_funding_required"
                    return
                if phase != "released_credit" and plan.get("retained_commission_minor"):
                    row.state, row.reason = (
                        "review",
                        "released_refund_contract_required",
                    )
                    return
                if uncertain and phase == row.phase:
                    row.state, row.reason = "review", "uncertain_write_not_replayed"
                    return
                row.phase, row.state = phase, "queued"
            elif action == "released_credit":
                from . import released

                _, escrow = released.observation(db, row, "inspect", config)
                released.credit(db, row, escrow, data, config)
                row.state, row.reason = "partial", released.REASON
            elif writing:
                row.phase, row.state = "inspect", "queued"
            elif action == "credit":
                page = data.get("pagination") if isinstance(data, dict) else None
                records = data.get("data") if isinstance(data, dict) else None
                if (
                    not isinstance(page, dict)
                    or not isinstance(records, list)
                    or len(records) > 100
                    or type(page.get("total")) is not int
                    or not 0 <= page["total"] <= 10000
                    or type(page.get("totalPages")) is not int
                    or not 1 <= page["totalPages"] <= 100
                    or type(page.get("isLastPage")) is not bool
                ):
                    raise ValueError()
                if row.history_total is not None and row.history_total != page["total"]:
                    # Append-only history changed during pagination. Restart the
                    # bounded read, retaining the source's outstanding liability.
                    row.credit_page, row.history_total, row.candidate_reference = (
                        1,
                        None,
                        None,
                    )
                else:
                    row.history_total = page["total"]
                    matches = [
                        r
                        for r in records
                        if isinstance(r, dict)
                        and r.get("creditType") == "credit"
                        and r.get("transactionType") == "escrow"
                        and isinstance(r.get("escrowDetails"), dict)
                        and r["escrowDetails"].get("paymentToken") == expected.token
                    ]
                    if len(matches) > 1 or (matches and row.candidate_reference):
                        raise ValueError()
                    if matches:
                        ref = matches[0].get("reference")
                        if not isinstance(ref, str) or not 1 <= len(ref) <= 100:
                            raise ValueError()
                        row.candidate_reference = ref
                    if page["isLastPage"]:
                        if row.candidate_reference:
                            row.phase = "confirm_credit"
                        else:
                            row.credit_page, row.history_total = 1, None
                    else:
                        if row.credit_page >= page["totalPages"]:
                            raise ValueError()
                        row.credit_page += 1
                row.state = "queued"
            else:
                provider_id, amount = contracts.credit(
                    data,
                    token=expected.token,
                    customer_id=expected.buyer_id,
                    expected_minor=gross,
                    merchant_id=config.PAYLUK_MERCHANT_ID,
                    environment=expected.environment,
                )
                if (
                    amount > row.expected_minor
                    or amount + minor_units(data.get("fee")) != gross
                    or minor_units(data.get("fee")) != expected.seller_fee_minor
                ):
                    raise ValueError()
                saved = db.scalar(
                    select(WalletCredit).where(
                        WalletCredit.environment == provider_environment(config),
                        WalletCredit.merchant_id == config.PAYLUK_MERCHANT_ID,
                        WalletCredit.provider_id == provider_id,
                    )
                )
                if saved and saved.refund_id != row.id:
                    raise ValueError()
                if not saved:
                    fingerprint = contracts.digest(data)
                    credit = WalletCredit(
                        id=uuid4(),
                        refund_id=row.id,
                        buyer_id=row.buyer_id,
                        binding_id=buyer_binding,
                        environment=provider_environment(config),
                        merchant_id=config.PAYLUK_MERCHANT_ID,
                        provider_id=provider_id,
                        amount_minor=amount,
                        record_digest=fingerprint,
                        observed_at=utcnow(),
                        encrypted_record="",
                    )
                    credit.encrypted_record = seal(
                        canonical(data).encode(),
                        f"payluk:wallet-credit:v1:{credit.id}:{row.id}:{fingerprint}",
                        config,
                    )
                    db.add(credit)
                    db.flush()
                    from .accounting import post_credit

                    try:
                        with db.begin_nested():
                            post_credit(db, row, credit)
                    except ValueError:
                        row.reason = "order_accounting_review"
                row.credited_minor = amount
                row.state = "credited" if amount == row.expected_minor else "partial"
                if row.reason == "order_accounting_review":
                    row.state = "review"
                else:
                    row.reason = (
                        None
                        if row.state == "credited"
                        else "original_escrow_fee_pending"
                    )
        except (ValueError, TypeError, KeyError):
            row.state, row.reason = "review", "provider_evidence_mismatch"
        if row.state == "queued":
            wake(db, row, delay_seconds=7)


async def process_event(factory, event_id, config=None):
    if config is None:
        from api.v1.utils.config import settings

        config = settings
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return
    with factory() as db:
        event = db.get(OutboxEvent, event_id)
        if not event or event.event_type != RUN:
            return
        ident = UUID(event.refs["refund_id"])
    await run(factory, ident, config)
