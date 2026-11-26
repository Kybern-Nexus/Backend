"""Durable withdrawal fences; an uncertain POST is recovered only by reading."""

from datetime import timedelta
from decimal import Decimal
import json
from uuid import UUID, uuid4
from fastapi import HTTPException

from sqlalchemy import select

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_financial_evidence import transaction_time
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.telemetry import observed_async

from . import contracts, service
from .models import WalletBank, WalletWithdrawal
from .provider import WalletAPI

RUN = "buyer_wallet.withdraw"
DONE = {"failed", "reversed", "review", "expired", "quoted"}


def canonical_time(row, data, config):
    """A stale terminal snapshot cannot unlock a newer wallet reservation."""
    now = utcnow()
    observed = transaction_time(
        data, earliest=row.submitted_at or row.created_at, now=now
    )
    if row.encrypted_record and row.record_digest:
        previous = json.loads(
            open_payload(
                row.encrypted_record,
                f"payluk:wallet-withdrawal:v1:{row.id}:{row.credential_scope}:{row.record_digest}",
                config,
            ),
            parse_float=Decimal,
        )
        if contracts.digest(previous) != row.record_digest:
            raise ValueError("Prior withdrawal evidence changed")
        if previous.get("updatedAt") or previous.get("createdAt"):
            prior = transaction_time(previous, earliest=row.created_at, now=now)
            if observed < prior:
                raise ValueError("Stale withdrawal evidence")
        elif row.paid_at and observed < row.paid_at:
            raise ValueError("Reversal precedes historical payout")
    return observed


def configure(config):
    return staging_config(config, "PAYLUK_STAGING_BUYER_WALLET_ENABLED")


def accept_event(db, event):
    # Outbox delivery receipt alone never authorizes a provider write.
    return None


def wake(db, row, due):
    row.next_at = due
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    deadline = jobs.schedule(db, RUN, {"withdrawal_id": row.id}, due)
    row.recovery_id = deadline.id


def sweep(db, config, *, now=None, limit=25):
    if not config.PAYLUK_STAGING_BUYER_WALLET_ENABLED:
        return 0
    configure(config)
    now = now or utcnow()
    rows = list(
        db.scalars(
            select(WalletWithdrawal)
            .where(
                WalletWithdrawal.state.not_in(DONE),
                WalletWithdrawal.credential_scope == credential_scope(config),
                WalletWithdrawal.next_at <= now,
                (
                    WalletWithdrawal.paid_at.is_(None)
                    | (WalletWithdrawal.paid_at >= now - timedelta(days=30))
                ),
                (
                    WalletWithdrawal.lease_until.is_(None)
                    | (WalletWithdrawal.lease_until <= now)
                ),
            )
            .order_by(WalletWithdrawal.next_at, WalletWithdrawal.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        from api.infrastructure.jobs.models import PersistedDeadline

        deadline = (
            db.get(PersistedDeadline, row.recovery_id) if row.recovery_id else None
        )
        event = (
            db.get(OutboxEvent, deadline.event_id)
            if deadline
            else db.get(OutboxEvent, row.event_id)
            if row.event_id
            else None
        )
        if (deadline and deadline.status == "pending") or (
            event and event.status in {"pending", "published"}
        ):
            continue
        if row.attempts >= 12 and row.paid_at is None:
            row.state, row.reason = (
                (
                    "expired"
                    if row.confirmed_at is None and row.submitted_at is None
                    else "review"
                ),
                "recovery_exhausted",
            )
        else:
            row.event_id = jobs.enqueue(db, RUN, {"withdrawal_id": row.id}).id
    return len(rows)


@observed_async("buyer_wallet.withdrawal")
async def run(factory, ident, config, *, api=None):
    provider_config = configure(config)
    now = utcnow()
    with factory.begin() as db:
        stub = db.get(WalletWithdrawal, ident)
        if not stub:
            return
        buyer_id = stub.buyer_id
        user = service.owner(db, stub.buyer_id)
        row = db.get(WalletWithdrawal, ident, populate_existing=True)
        if row.state in DONE or row.lease_until and row.lease_until > now:
            return
        if row.paid_at and row.paid_at < now - timedelta(days=30):
            return
        if row.credential_scope != credential_scope(config):
            row.state, row.reason = "review", "credential_changed"
            return
        bank_row = db.get(WalletBank, row.bank_id)
        customer = db.get(PaylukCustomerBinding, row.binding_id)
        bank = service.bank_secret(bank_row, config)
        if (
            service.private_digest(bank, config) != row.bank_digest
            or not customer
            or customer.state != "verified"
        ):
            row.state, row.reason = "review", "account_changed"
            return
        action = (
            "quote"
            if row.state == "quoting"
            else "execute"
            if row.state == "confirmed"
            else "lookup"
        )
        if action in {"quote", "execute"}:
            try:
                service.totals(db, user.id, config)
            except HTTPException:
                row.state, row.reason = "review", "wallet_reconciliation_required"
                return
            current = service.binding(db, user, config)
            if (
                current.id != row.binding_id
                or bank_row.state != "confirmed"
                or bank_row.expires_at <= now
                or bank_row.id != service.latest_bank(db, row.buyer_id, config)
                or row.expires_at <= now
            ):
                row.state = "expired"
                return
            if action == "execute" and (
                not row.confirmation_id
                or not row.confirmed_at
                or row.quote_version != service.quote_version(row)
            ):
                row.state, row.reason = "review", "consent_changed"
                return
        if row.attempts >= 12 and row.paid_at is None:
            row.state, row.reason = (
                (
                    "expired"
                    if row.confirmed_at is None and row.submitted_at is None
                    else "review"
                ),
                "recovery_exhausted",
            )
            return
        lease, due = budget.reserve(db, config, now=now)
        if not lease:
            wake(db, row, due)
            return
        claim = uuid4()
        row.claim_id, row.lease_until = (
            claim,
            now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS),
        )
        if row.paid_at is None:
            row.attempts += 1
        if action == "quote":
            row.state = "quote_unknown"  # Durable fence BEFORE create-intent.
        elif action == "execute":
            row.state, row.submitted_at = "submitting", now
        wake(db, row, row.lease_until)
        reference, customer_id, principal = (
            row.reference,
            customer.customer_id,
            row.amount_minor,
        )
    client = api or WalletAPI(provider_config)
    data, error = None, None
    try:
        if action == "quote":
            data = await client.intent(customer_id, reference, principal, bank)
        elif action == "execute":
            # The POST response is not financial finality; reconcile history.
            await client.execute(customer_id, reference)
        else:
            data = await client.history(customer_id, reference)
    except Exception as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        budget.release(
            factory, config, lease, retry_after=getattr(error, "retry_after", 0)
        )
    with factory.begin() as db:
        service.owner(db, buyer_id)
        row = db.get(WalletWithdrawal, ident, populate_existing=True)
        if row.claim_id != claim:
            return
        row.claim_id = row.lease_until = None
        if data is None:
            if row.state == "submitting":
                row.state = "unknown"
            wake(
                db,
                row,
                utcnow()
                + timedelta(
                    seconds=max(
                        7 if error is None else 30, getattr(error, "retry_after", 0)
                    )
                ),
            )
            return
        service.retain_observation(db, row, action, data, config)
        try:
            provider_id, fee, state = contracts.withdrawal(
                data,
                reference=row.reference,
                customer_id=customer_id,
                bank=bank,
                amount_minor=row.amount_minor,
                provider_id=row.provider_id,
                fee_minor=row.fee_minor,
                merchant_id=config.PAYLUK_MERCHANT_ID,
                environment=provider_config.environment,
            )
            if row.confirmed_at is None:
                if state != "pending" or row.amount_minor + fee > row.reserved_minor:
                    raise ValueError("Unfunded or executed quote")
                row.provider_id, row.fee_minor = provider_id, fee
                row.reserved_minor = row.amount_minor + fee
                row.quote_version = service.quote_version(row)
                row.state = "quoted" if row.expires_at > utcnow() else "expired"
            else:
                observed = canonical_time(row, data, config)
                if state == "reversed":
                    if row.paid_at is None:
                        raise ValueError("Reversal without verified success")
                    row.state, row.reason = "reversed", "provider_reversal"
                elif state == "success":
                    row.state, row.paid_at = "succeeded", row.paid_at or observed
                elif row.paid_at is not None:
                    row.state, row.reason = "review", "post_success_discrepancy"
                elif state == "failed":
                    row.state = "failed"
                else:
                    row.state = "pending"
            row.record_digest = contracts.digest(data)
            row.encrypted_record = seal(
                canonical(data).encode(),
                f"payluk:wallet-withdrawal:v1:{row.id}:{row.credential_scope}:{row.record_digest}",
                config,
            )
        except (ValueError, TypeError, KeyError):
            row.state, row.reason = "review", "provider_evidence_mismatch"
        if row.state not in DONE:
            wake(db, row, utcnow() + timedelta(seconds=900 if row.paid_at else 60))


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
        ident = UUID(event.refs["withdrawal_id"])
    await run(factory, ident, config)
