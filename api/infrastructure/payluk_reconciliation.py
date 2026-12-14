"""Durable read-only provider verification. Never creates financial authority."""

import asyncio
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import (
    PaylukAPIUnavailable,
    StagingAPI,
    identifier,
    minor_units,
)
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_execution_models import (
    PaylukAPIBudget,
    PaylukVerification,
)
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.infrastructure.payluk_persistence import read_notification, staging_config
from api.infrastructure.telemetry import observed_async

EVENTS = {"payluk.verify", "payluk.recover"}
TERMINAL = {"verified", "review", "dead"}


def accept_event(db, event):
    # Consumption commits before any provider IO in process_event.
    return None


def recovery(db, row, due):
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    deadline = jobs.schedule(db, "payluk.recover", {"verification_id": row.id}, due)
    db.flush()
    row.recovery_id = deadline.id


def enqueue(db, intake, config):
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED or intake.state != "pending":
        return None
    row = db.scalar(select(PaylukVerification).where(PaylukVerification.intake_id == intake.id))
    if row:
        return row.id
    now = utcnow()
    row = PaylukVerification(id=uuid4(), intake_id=intake.id, state="queued", attempts=0, created_at=now, updated_at=now)
    db.add(row)
    db.flush()
    jobs.enqueue(db, "payluk.verify", {"verification_id": row.id})
    recovery(db, row, now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS))
    return row.id


def sweep(factory, config, *, limit=25, now=None):
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED:
        return 0
    staging_config(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
    now = now or utcnow()
    from api.infrastructure.payluk_sessions import recover_sessions
    count = recover_sessions(factory, config, limit=limit, now=now)
    from api.infrastructure.payluk_escrows import recover_escrows
    count += recover_escrows(factory, config, limit=limit, now=now)
    from api.infrastructure.payluk_capture_workflow import sweep_captures
    count += sweep_captures(factory, config, limit=limit, now=now)
    if config.PAYLUK_STAGING_APPLY_ENABLED:
        # Projection repair commits before acquiring any commercial order locks.
        from api.infrastructure.payluk_settlement_guard import backfill_settlements
        with factory.begin() as db:
            count += backfill_settlements(db, config=config, limit=min(limit, 100))
        from api.infrastructure.payluk_commission_updates import (
            sync as sync_commissions,
        )
        with factory.begin() as db:
            count += sync_commissions(db, config=config, limit=min(limit, 100), now=now)
        from api.infrastructure.payluk_commission_poll import (
            sweep as sweep_commission_polls,
        )
        with factory.begin() as db:
            count += sweep_commission_polls(db, config, limit=min(limit, 100), now=now)
    with factory.begin() as db:
        from api.modules.buyer_wallet.funding_runner import sweep as sweep_funding
        count += sweep_funding(db, config, limit=min(limit, 100), now=now)
        from api.modules.buyer_wallet.runner import sweep as sweep_wallet
        count += sweep_wallet(db, config, limit=min(limit, 100), now=now)
        from api.modules.buyer_wallet.refunds import sweep as sweep_wallet_refunds
        count += sweep_wallet_refunds(db, config, limit=min(limit, 100), now=now)
        from api.infrastructure.payluk_settlement_poll import (
            sweep as sweep_settlement_polls,
        )
        count += sweep_settlement_polls(db, config, limit=min(limit, 100), now=now)
        from api.infrastructure.payluk_settlement_cases import sync as sync_settlements
        count += sync_settlements(db, config=config, limit=min(limit, 100))
        rows = list(db.scalars(select(PaylukWebhookIntake).where(
            PaylukWebhookIntake.environment == provider_environment(config), PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID,
            PaylukWebhookIntake.state == "pending",
        ).order_by(PaylukWebhookIntake.created_at, PaylukWebhookIntake.id).limit(limit).with_for_update(skip_locked=True)))
        for intake in rows:
            ident = enqueue(db, intake, config)
            row = db.get(PaylukVerification, ident)
            if row.state in TERMINAL or row.lease_until and row.lease_until > now:
                continue
            old = db.get(PersistedDeadline, row.recovery_id) if row.recovery_id else None
            if old and old.status == "pending":
                continue
            event = db.get(OutboxEvent, old.event_id) if old else None
            if event and event.status in {"pending", "published"}:
                continue
            if event and event.status == "dead":
                row.state, row.reason, intake.state = "dead", "delivery_dead", "review"
                continue
            recovery(db, row, now)
            count += 1
    return count


def canonical_check(event, received, record):
    """Bind a canonical resource; mutable states may advance out of order.

    The returned snapshot is evidence only, not TrustedObservation, a quote or
    a release/refund instruction. Application/order binding remains mandatory.
    """
    data = record.data
    identifier(data.get("id"))
    if data["id"] != received.get("id"):
        raise ValueError("Provider identity mismatch")
    if event.startswith("escrow."):
        if data.get("paymentToken") != received.get("paymentToken"):
            raise ValueError("Provider token mismatch")
        if data.get("status") not in {"PENDING", "ONGOING", "COMPLETED", "CLAIMED", "DISPUTED", "INVESTIGATING", "REFUNDED", "SPLIT"}:
            raise ValueError("Unknown escrow status")
        if data.get("state") not in {"AWAITING_PAYMENT", "OPENED", "CLOSED"}:
            raise ValueError("Unknown escrow state")
        for field in ["amount", "fee", "additionalFee"]:
            minor_units(data[field])
    else:
        if data.get("reference") != received.get("reference") or data.get("transactionType") != event.split(".")[1]:
            raise ValueError("Provider transaction mismatch")
        if data.get("status") not in {"success", "failed", "reversed"} or data.get("currency") != "NGN":
            raise ValueError("Unknown transaction status")
        for field in ["amount", "fee"]:
            if minor_units(data[field]) != minor_units(received[field]):
                raise ValueError("Provider amount mismatch")
        for field in ["creditType", "currency", "customerId"]:
            if field in data and data[field] != received.get(field):
                raise ValueError("Provider customer mismatch")
    if "merchantId" in data and type(data["merchantId"]) is not int:
        raise ValueError("Provider scope mismatch")
    for field in ["merchantId", "environment"]:
        if field in data and data[field] != received.get(field):
            raise ValueError("Provider scope mismatch")
    return canonical(data)


@observed_async("payluk.verify")
async def process_event(factory, event_id, *, config=None, adapter=None, now=None):
    if config is None:
        from api.v1.utils.config import settings
        config = settings
    if not config.PAYLUK_STAGING_RECONCILIATION_ENABLED:
        return "disabled"
    provider = staging_config(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
    supplied_clock = now is not None
    now = now or utcnow()
    lease = uuid4()
    with factory.begin() as db:
        event = db.get(OutboxEvent, UUID(str(event_id)))
        if not event or event.event_type not in EVENTS:
            return "irrelevant"
        row = db.get(PaylukVerification, UUID(event.refs["verification_id"]))
        if not row:
            return "irrelevant"
        intake = db.scalar(select(PaylukWebhookIntake).where(PaylukWebhookIntake.id == row.intake_id).with_for_update())
        row = db.get(PaylukVerification, row.id, with_for_update=True, populate_existing=True)
        if intake.environment != provider_environment(config) or intake.merchant_id != config.PAYLUK_MERCHANT_ID:
            return "unavailable"
        if row.state in TERMINAL:
            return row.state
        if intake.state != "pending":
            row.state, row.reason = "review", "notification_conflict"
            return "review"
        if row.lease_until and row.lease_until > now:
            return "busy"
        # Invalidate an expired worker before a budget deferral can yield.
        row.lease_id = row.lease_until = None
        if row.attempts >= config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
            row.state, row.reason, intake.state = "dead", "attempt_limit", "review"
            return "dead"
        try:
            received = json.loads(read_notification(intake, config), parse_float=Decimal)["data"]
            if intake.event.startswith("payment."):
                merchant_leg = intake.event.split(".")[1] in {"commission", "delivery"}
                customer_id = None if merchant_leg else received.get("customerId")
                if not merchant_leg and not db.scalar(select(PaylukCustomerBinding.id).where(
                    PaylukCustomerBinding.environment == provider_environment(config), PaylukCustomerBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
                    PaylukCustomerBinding.customer_id == customer_id, PaylukCustomerBinding.state == "verified",
                )):
                    raise ValueError()
            else:
                customer_id = None
        except (ValueError, KeyError, TypeError):
            row.state, row.reason, intake.state = "review", "binding_unavailable", "review"
            return "review"
        db.execute(insert(PaylukAPIBudget).values(merchant_id=config.PAYLUK_MERCHANT_ID, next_at=now).on_conflict_do_nothing())
        budget = db.get(PaylukAPIBudget, config.PAYLUK_MERCHANT_ID, with_for_update=True)
        due = max(budget.next_at, budget.lease_until or now)
        if due > now:
            row.state, row.updated_at = "retry", now
            recovery(db, row, due)
            return "deferred"
        until = now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        budget.next_at = now + timedelta(seconds=config.PAYLUK_API_MIN_INTERVAL_SECONDS)
        budget.lease_id, budget.lease_until = lease, until
        row.lease_id, row.lease_until = lease, until
        row.attempts += 1
        row.state, row.updated_at = "running", now
        recovery(db, row, until)
        verification_id, intake_id, event_type = row.id, intake.id, intake.event

    owned = adapter is None
    api = adapter or StagingAPI(provider)
    outcome, normalized, retry_after = "retry", None, 60
    try:
        request = api.escrow(received["paymentToken"]) if event_type.startswith("escrow.") else api.transaction(received["reference"], customer_id=customer_id)
        record = await asyncio.wait_for(request, config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS)
        normalized = canonical_check(event_type, received, record)
        outcome = "verified"
    except PaylukAPIUnavailable as exc:
        retry_after = exc.retry_after
    except (ValueError, KeyError, TypeError):
        outcome = "review"
    except Exception:
        # No provider exceptions, bank details or raw responses enter the audit.
        outcome = "retry"
    finally:
        if owned:
            await api.close()

    finished_at = now if supplied_clock else utcnow()
    with factory.begin() as db:
        intake = db.get(PaylukWebhookIntake, intake_id, with_for_update=True)
        row = db.get(PaylukVerification, verification_id, with_for_update=True)
        budget = db.get(PaylukAPIBudget, config.PAYLUK_MERCHANT_ID, with_for_update=True)
        if row.lease_id != lease:
            return "stale"
        if budget.lease_id == lease:
            budget.lease_id = budget.lease_until = None
        row.lease_id = row.lease_until = None
        row.updated_at = finished_at
        if intake.state != "pending":
            outcome = "review"
        if outcome == "verified":
            row.canonical_digest = hashlib.sha256(normalized.encode()).hexdigest()
            aad = f"payluk:canonical:v1:{row.id}:{intake.id}:{row.canonical_digest}"
            row.encrypted_canonical = seal(normalized.encode(), aad, config)
            from api.infrastructure.payluk_settlement_guard import project_settlement
            canonical_data = json.loads(normalized)
            project_settlement(row, intake.event, canonical_data)
            row.state, row.reason, intake.state = "verified", None, "verified"
            jobs.cancel_deadline(db, row.recovery_id)
            if config.PAYLUK_STAGING_APPLY_ENABLED and intake.event.startswith("payment.commission."):
                jobs.enqueue(db, "payluk.commission.update", {"verification_id": row.id})
            if config.PAYLUK_STAGING_CAPTURE_ENABLED and intake.event=="payment.escrow.success":
                jobs.enqueue(db,"payluk.capture.discover",{"intake_id":intake.id})
            if intake.event == "escrow.claimed":
                from api.modules.notifications import payluk_claims

                payluk_claims.publish(db, intake, row, canonical_data, config)
            dispatch_verified_lifecycle(db, intake.event, canonical_data)
        elif outcome == "review":
            row.state, row.reason, intake.state = "review", "canonical_mismatch", "review"
            jobs.cancel_deadline(db, row.recovery_id)
        else:
            row.state, row.reason = "retry", "provider_unavailable"
            budget.next_at = max(budget.next_at, finished_at + timedelta(seconds=retry_after))
            if row.attempts >= config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
                row.state, intake.state = "dead", "review"
                jobs.cancel_deadline(db, row.recovery_id)
            else:
                recovery(db, row, finished_at + timedelta(seconds=max(retry_after, min(3600, 30 * 2 ** row.attempts))))
        return row.state


def dispatch_verified_lifecycle(db, event_name: str, canonical_data: dict):
    """Trigger immediate downstream commerce reconciliation for verified webhook events."""
    if not isinstance(canonical_data, dict):
        return
    if event_name.startswith("payment.withdrawal."):
        ref = canonical_data.get("reference")
        if not isinstance(ref, str) or not ref:
            return
        from api.modules.commerce.payout_models import PayoutRequest

        payout = db.scalar(
            select(PayoutRequest).where(
                PayoutRequest.provider == "payluk",
                PayoutRequest.reference == ref,
            )
        )
        if payout and (
            payout.state not in {"succeeded", "reversed"}
            and not (payout.state == "failed" and payout.restored_at is not None)
        ):
            jobs.enqueue(db, "commerce.payout.recover", {"payout_id": payout.id})
        return

    if event_name == "escrow.claimed" and canonical_data.get("state") != "CLOSED":
        return  # An active claim is a buyer notice, not a release outcome.

    if event_name in {
        "escrow.completed",
        "escrow.claimed",
        "escrow.disputed",
        "escrow.refunded",
        "escrow.split",
    }:
        escrow_id = canonical_data.get("id")
        token = canonical_data.get("paymentToken")
        if not escrow_id and not token:
            return
        from api.infrastructure.payluk_order_models import PaylukOrderBinding
        from api.modules.commerce.payment_models import PaymentAttempt

        query = select(PaylukOrderBinding)
        if escrow_id:
            query = query.where(PaylukOrderBinding.escrow_id == escrow_id)
        else:
            query = query.where(PaylukOrderBinding.token == token)
        binding = db.scalar(query)
        if not binding:
            return
        attempt = db.get(PaymentAttempt, binding.attempt_id)
        if not attempt:
            return

        if event_name in {"escrow.completed", "escrow.claimed"}:
            from api.modules.commerce.ledger_models import LedgerItem
            from api.modules.commerce.orchestration_models import ReleaseIntent

            intents = db.scalars(
                select(ReleaseIntent)
                .join(LedgerItem, LedgerItem.id == ReleaseIntent.item_id)
                .where(
                    LedgerItem.order_id == attempt.order_id,
                    ReleaseIntent.provider == "payluk",
                    ReleaseIntent.state.in_(
                        {"unknown", "pending", "submitting", "waiting_provider"}
                    ),
                )
            ).all()
            for intent in intents:
                jobs.enqueue(db, "commerce.release.recover", {"intent_id": intent.id})
        else:
            from api.modules.buyer_wallet.models import WalletRefund

            refunds = db.scalars(
                select(WalletRefund).where(
                    WalletRefund.attempt_id == attempt.id,
                    WalletRefund.state.in_({"queued", "unknown", "reading", "submitting"}),
                )
            ).all()
            for refund in refunds:
                jobs.enqueue(db, "buyer_wallet.refund", {"refund_id": refund.id})
