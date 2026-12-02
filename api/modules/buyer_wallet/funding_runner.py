"""Submit-once refund transfers: canonical seller debit AND buyer credit required."""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.telemetry import observed_async
from api.modules.commerce import payouts, store_credit
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder

from . import funding, service, transfers
from .funding_models import RefundFunding
from .models import WalletRefund
from .provider import WalletAPI
from .runner import configure


def locked(db, ident, *, wallet=False):
    stub = db.get(RefundFunding, ident)
    if not stub:
        return None
    if wallet:
        # A later hold changes spendable buyer cash: serialize it with bank
        # withdrawals first. Transfer credit itself only increases cash and
        # does not need a buyer-row lock after commerce order locks.
        service.owner(db, stub.buyer_id, historical=True)
    payouts.gate(db, stub.store_id)
    db.refresh(stub)
    refund = db.get(WalletRefund, stub.refund_id)
    orders = {refund.order_id}
    for allocation in stub.allocations:
        item = db.get(LedgerItem, UUID(allocation["item_id"]))
        if item:
            orders.add(item.order_id)
    for order_id in sorted(orders, key=str):
        db.scalar(
            select(CheckoutOrder).where(CheckoutOrder.id == order_id).with_for_update()
        )
    store_credit.lock(db, stub.buyer_id)
    return db.scalar(
        select(RefundFunding)
        .where(RefundFunding.id == ident)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def sweep(db, config, *, limit=25, now=None):
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return 0
    now = now or utcnow()
    rows = list(
        db.scalars(
            select(RefundFunding)
            .where(
                RefundFunding.credential_scope == credential_scope(config),
                or_(
                    RefundFunding.state.not_in(funding.TERMINAL | {"quoted"}),
                    and_(
                        RefundFunding.state == "credited",
                        RefundFunding.reconciliation_required_at.is_(None),
                        RefundFunding.credited_at
                        >= now
                        - timedelta(
                            seconds=config.PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS
                        ),
                    ),
                ),
                RefundFunding.next_at <= now,
                RefundFunding.lease_until.is_(None)
                | (RefundFunding.lease_until <= now),
            )
            .order_by(RefundFunding.next_at, RefundFunding.id)
            .limit(limit)
        )
    )
    for row in rows:
        jobs.enqueue(db, funding.RUN, {"funding_id": row.id})
        row.next_at = now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
    return len(rows)


@observed_async("buyer_wallet.funding")
async def run(factory, ident, config, *, api=None):
    provider = configure(config)
    with factory() as db:
        existing = db.get(RefundFunding, ident)
        credited = existing is not None and existing.state == "credited"
    if credited:
        return await monitor(factory, ident, config, api=api)
    with factory.begin() as db:
        row = locked(db, ident)
        if not row or row.state in funding.TERMINAL | {"quoted"}:
            return
        now = utcnow()
        if row.credential_scope != credential_scope(config):
            return
        if row.lease_until and row.lease_until > now:
            return
        if row.confirmed_at is None and row.expires_at <= now:
            row.state = "expired"
            return
        if row.attempts >= 12 + config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
            row.state, row.reason = "review", "recovery_exhausted"
            return
        phase = row.phase
        if row.state == "quote_unknown":
            phase = "quote_read"
        if row.state in {"submitting", "unknown"} and row.phase in {
            "execute",
            "sender",
        }:
            phase = "sender"
        # Rechecking the original approved source never authorizes another write.
        if phase in {"recheck", "recheck_phone", "intent", "execute"}:
            try:
                funding.validate(db, db.get(WalletRefund, row.refund_id), config, row)
                funding.reservation_proof(db, row)
            except (HTTPException, ValueError):
                row.state, row.reason = "review", "funding_scope_changed"
                return
            if funding.version(row) != row.quote_version:
                row.state, row.reason = "review", "consent_changed"
                return
        lease, due = budget.reserve(db, config, now=now)
        if not lease:
            row.next_at = due
            return
        claim = uuid4()
        row.claim_id = claim
        row.lease_until = now + timedelta(
            seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS
        )
        row.attempts += 1
        if phase == "quote":
            row.state = "quote_unknown"
        if phase == "execute":
            row.state = "submitting"
            row.submitted_at = now
        seller, buyer, reference, amount = (
            row.seller_customer_id,
            row.buyer_customer_id,
            row.reference,
            row.amount_minor,
        )
        context = funding.secret(row, config) if row.context else None
    client = api or WalletAPI(provider)
    data, error = None, None
    try:
        if phase in {"recipient", "recheck"}:
            data = await client.customer(buyer)
        elif phase in {"phone", "recheck_phone"}:
            data = await client.verify_phone(seller, context["phone"])
        elif phase == "quote":
            data = await client.transfer_intent(seller, reference, amount, context)
        elif phase == "execute":
            await client.execute(seller, reference)
            data = {"acknowledged": True}
        else:
            data = await client.history(
                buyer if phase == "buyer" else seller, reference
            )
    except Exception as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        budget.release(
            factory, config, lease, retry_after=getattr(error, "retry_after", 0)
        )
    with factory.begin() as db:
        row = locked(db, ident)
        if not row or row.claim_id != claim:
            return
        row.claim_id = row.lease_until = None
        row.next_at = utcnow() + timedelta(
            seconds=max(7, getattr(error, "retry_after", 0))
        )
        if data is None:
            if row.submitted_at:
                row.state = "unknown"
                row.phase = "sender"
            return
        funding.retain(db, row, phase, data, config)
        try:
            if phase in {"recipient", "recheck"}:
                resolved = transfers.recipient(data, row.buyer_customer_id)
                resolved["narration"] = "MartsPlaza refund " + row.reference
                if phase == "recheck" and resolved != funding.secret(row, config):
                    raise ValueError("Recipient changed")
                if phase == "recipient":
                    row.context = seal(
                        canonical(resolved).encode(),
                        funding.aad(row, "recipient"),
                        config,
                    )
                row.phase = "phone" if phase == "recipient" else "recheck_phone"
            elif phase in {"phone", "recheck_phone"}:
                transfers.verified_phone(data, funding.secret(row, config))
                row.phase = "quote" if phase == "phone" else "intent"
            elif phase == "execute":
                # No financial effect is inferred from the write acknowledgement.
                row.state = "unknown"
                row.phase = "sender"
            else:
                ident, fee, state, observed = transfers.receipt(
                    data,
                    reference=row.reference,
                    customer_id=row.buyer_customer_id
                    if phase == "buyer"
                    else row.seller_customer_id,
                    amount_minor=row.amount_minor,
                    direction="credit" if phase == "buyer" else "debit",
                    wallet=funding.secret(row, config),
                    earliest=row.submitted_at or row.created_at,
                    now=utcnow(),
                    merchant_id=config.PAYLUK_MERCHANT_ID,
                    environment=provider.environment,
                    fee_minor=0 if phase == "buyer" else row.fee_minor,
                    operation_id=row.buyer_operation_id
                    if phase == "buyer"
                    else row.sender_operation_id,
                )
                if phase in {"quote", "quote_read"}:
                    if state != "pending":
                        raise ValueError("Intent already executed")
                    row.sender_operation_id = ident
                    row.fee_minor = fee
                    row.quote_version = funding.version(row)
                    row.state = "quoted"
                    row.phase = "intent"
                elif phase == "intent":
                    if state != "pending":
                        raise ValueError("Intent is no longer pending")
                    row.phase = "execute"
                elif phase == "sender":
                    if state == "success":
                        if row.sender_record is None:
                            row.sender_record = seal(
                                canonical(data).encode(),
                                funding.aad(row, "sender"),
                                config,
                            )
                        row.phase = "buyer"
                    elif state == "failed":
                        if row.sender_record or row.buyer_record or row.fee_minor:
                            raise ValueError(
                                "Prior success or fee return needs reconciliation"
                            )
                        funding.movement(
                            db,
                            row,
                            "failure",
                            "seller_processing",
                            "seller_available",
                            observed,
                        )
                        row.state = "failed"
                        row.reason = "provider_transfer_failed"
                    elif state == "reversed":
                        raise ValueError("Transfer reversal requires reconciliation")
                elif phase == "buyer":
                    if state == "success":
                        if ident == row.sender_operation_id:
                            raise ValueError("Distinct buyer cash receipt required")
                        row.buyer_operation_id = ident
                        row.buyer_record = seal(
                            canonical(data).encode(), funding.aad(row, "buyer"), config
                        )
                        with db.begin_nested():
                            funding.complete(db, row, observed, config)
                    elif state in {"failed", "reversed"}:
                        raise ValueError("Buyer cash not credited")
        except (ValueError, TypeError, KeyError, HTTPException):
            row.state, row.reason = "review", "provider_evidence_mismatch"
        if row.state not in funding.TERMINAL | {"quoted"}:
            jobs.schedule(db, funding.RUN, {"funding_id": row.id}, row.next_at)
        elif row.state == "credited":
            jobs.schedule(db, funding.RUN, {"funding_id": row.id}, row.next_at)


async def monitor(factory, ident, config, *, api=None):
    """Read-only follow-up; changed transfers hold cash, never repeat the write."""
    provider = configure(config)
    with factory.begin() as db:
        row = locked(db, ident, wallet=True)
        now = utcnow()
        if (
            not row
            or row.state != "credited"
            or row.reconciliation_required_at
            or row.credential_scope != credential_scope(config)
            or row.next_at > now
            or row.credited_at
            < now - timedelta(seconds=config.PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS)
            or row.lease_until
            and row.lease_until > now
        ):
            return
        lease, due = budget.reserve(db, config, now=now)
        if not lease:
            row.next_at = due
            return
        claim = uuid4()
        row.claim_id, row.lease_until = (
            claim,
            now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS),
        )
        phase = row.phase
        customer = (
            row.seller_customer_id if phase == "sender" else row.buyer_customer_id
        )
        reference = row.reference
    client = api or WalletAPI(provider)
    data, error = None, None
    try:
        data = await client.history(customer, reference)
    except Exception as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        budget.release(
            factory, config, lease, retry_after=getattr(error, "retry_after", 0)
        )
    with factory.begin() as db:
        row = locked(db, ident, wallet=True)
        if not row or row.claim_id != claim:
            return
        row.claim_id = row.lease_until = None
        row.next_at = utcnow() + timedelta(
            seconds=max(
                config.PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS,
                getattr(error, "retry_after", 0),
            )
        )
        if data is not None:
            funding.retain(db, row, "monitor_" + phase, data, config)
            try:
                _, _, state, _ = transfers.receipt(
                    data,
                    reference=row.reference,
                    customer_id=customer,
                    amount_minor=row.amount_minor,
                    direction="debit" if phase == "sender" else "credit",
                    wallet=funding.secret(row, config),
                    earliest=row.credited_at,
                    now=utcnow(),
                    merchant_id=config.PAYLUK_MERCHANT_ID,
                    environment=provider.environment,
                    fee_minor=row.fee_minor if phase == "sender" else 0,
                    operation_id=row.sender_operation_id
                    if phase == "sender"
                    else row.buyer_operation_id,
                )
                if state != "success":
                    raise ValueError("Previously credited transfer changed")
                row.phase = "buyer" if phase == "sender" else "sender"
            except (ValueError, TypeError, KeyError):
                row.reconciliation_required_at = utcnow()
                row.reason = "transfer_reconciliation_required"
        if not row.reconciliation_required_at:
            jobs.schedule(db, funding.RUN, {"funding_id": row.id}, row.next_at)


async def process_event(factory, event_id, config=None):
    if config is None:
        from api.v1.utils.config import settings

        config = settings
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return
    with factory() as db:
        event = db.get(OutboxEvent, event_id)
        if not event or event.event_type != funding.RUN:
            return
        ident = UUID(event.refs["funding_id"])
    await run(factory, ident, config)
