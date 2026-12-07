"""Durable, budgeted GET-only refresh of already-bound commission receipts."""

import asyncio
import hashlib
import json
from datetime import UTC, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure import payluk_budget as budget
from api.infrastructure import payluk_commissions as commissions
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.payluk_api import (
    CanonicalRecord,
    PaylukAPIUnavailable,
    StagingAPI,
)
from api.infrastructure.payluk_commission_models import (
    PaylukCommissionObservation as Observation,
)
from api.infrastructure.payluk_commission_models import PaylukCommissionPoll as Poll
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import (
    credential_scope,
    locked_historical_attempt,
)
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.telemetry import observed_async
from api.modules.commerce import finance_cases
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

EVENT = "payluk.commission.poll"


def aad(row):
    return f"payluk:commission-poll:v1:{row.id}:{row.attempt_id}:{row.provider_id}:{row.credential_scope}:{row.context_digest}:{row.record_digest}:{row.observed_at.astimezone(UTC).isoformat()}"


def enabled(config):
    return (
        config.PAYLUK_STAGING_COMMISSION_POLL_ENABLED
        and config.PAYLUK_STAGING_APPLY_ENABLED
        and config.PAYLUK_STAGING_RECONCILIATION_ENABLED
    )


def hold(db, row, reason, now):
    row.state, row.reason, row.claim_id, row.lease_until = "review", reason, None, None
    finance_cases.open_case(
        db, "settlement", row.attempt_id, reason, financial_hold=True, now=now
    )


def sweep(db, config, *, limit=25, now=None):
    if not enabled(config):
        return 0
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Use a bounded poll batch")
    commissions.configure(config)
    now = now or utcnow()
    scope = credential_scope(config)
    known = db.scalars(
        select(Observation)
        .where(
            Observation.merchant_id == config.PAYLUK_MERCHANT_ID,
            Observation.credential_scope == scope,
            Observation.state.in_(["recorded", "waiver_due"]),
            ~exists(
                select(Poll.id).where(
                    Poll.merchant_id == Observation.merchant_id,
                    Poll.provider_id == Observation.provider_id,
                )
            ),
        )
        .order_by(Observation.observed_at, Observation.id)
        .limit(limit)
    )
    for source in known:
        binding = db.get(PaylukOrderBinding, source.attempt_id)
        db.execute(
            insert(Poll)
            .values(
                id=uuid4(),
                attempt_id=source.attempt_id,
                source_id=source.id,
                merchant_id=source.merchant_id,
                provider_id=source.provider_id,
                credential_scope=scope,
                context_digest=binding.context_digest,
                state="ready",
                attempts=0,
                next_at=source.observed_at
                + timedelta(seconds=config.PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS),
                fresh_until=source.observed_at
                + timedelta(
                    seconds=config.PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS
                ),
                monitor_until=source.observed_at
                + timedelta(seconds=config.PAYLUK_COMMISSION_POLL_WINDOW_SECONDS),
            )
            .on_conflict_do_nothing(constraint="uq_payluk_commission_poll")
        )
    rows = db.scalars(
        select(Poll)
        .where(
            Poll.merchant_id == config.PAYLUK_MERCHANT_ID,
            Poll.credential_scope == scope,
            Poll.state.in_({"ready", "reading"}),
            Poll.next_at <= now,
        )
        .order_by(Poll.next_at, Poll.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    count = 0
    for row in rows:
        if row.lease_until and row.lease_until > now:
            continue
        old = db.get(OutboxEvent, row.event_id) if row.event_id else None
        if old and old.status in {"pending", "published"}:
            continue
        if old and old.status == "dead":
            hold(db, row, "commission_poll_delivery_dead", now)
            continue
        if row.monitor_until <= now:
            hold(db, row, "commission_poll_window_elapsed", now)
            continue
        event = jobs.enqueue(db, EVENT, {"poll_id": row.id}, now=now)
        db.flush()
        row.event_id, row.state = event.id, "reading"
        row.claim_id = row.lease_until = None
        row.next_at = now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
        count += 1
    return count


def accept_event(db, event):
    return None


def context(db, ident, config):
    stub = db.get(Poll, ident)
    if not stub:
        return None
    attempt = db.get(PaymentAttempt, stub.attempt_id)
    order = db.get(CheckoutOrder, attempt.order_id)
    locked_historical_attempt(db, order.buyer_id, attempt.id)
    row = db.get(Poll, ident, with_for_update=True, populate_existing=True)
    binding = db.get(PaylukOrderBinding, row.attempt_id)
    if (
        row.merchant_id != config.PAYLUK_MERCHANT_ID
        or row.credential_scope != credential_scope(config)
        or row.context_digest != binding.context_digest
    ):
        raise ValueError("Commission binding changed")
    commissions.load(db, order.reference, config)
    if row.checked_at:
        if not row.observed_at or not row.encrypted_record or not row.record_digest:
            raise ValueError("Commission poll proof unavailable")
        latest = open_payload(row.encrypted_record, aad(row), config)
        if hashlib.sha256(latest).hexdigest() != row.record_digest:
            raise ValueError("Commission poll proof changed")
    source = db.get(Observation, row.source_id)
    if (
        not source
        or source.state not in {"recorded", "waiver_due"}
        or source.attempt_id != row.attempt_id
        or source.provider_id != row.provider_id
        or source.credential_scope != row.credential_scope
        or source.merchant_id != row.merchant_id
    ):
        raise ValueError("Commission source changed")
    raw = open_payload(source.encrypted_record, commissions.aad(source), config)
    if hashlib.sha256(raw).hexdigest() != source.canonical_digest:
        raise ValueError("Commission source unavailable")
    data = json.loads(raw, parse_float=Decimal)
    if data.get("id") != row.provider_id or data.get("transactionType") != "commission":
        raise ValueError("Commission identity changed")
    reference = data.get("reference")
    import re

    if not isinstance(reference, str) or not re.fullmatch(
        r"[a-zA-Z0-9_.:-]{1,100}", reference
    ):
        raise ValueError("Invalid reference")
    return row, order.reference, reference


@observed_async("payluk.commission.poll")
async def process_event(factory, event_id, *, config=None, adapter=None, now=None):
    if config is None:
        from api.v1.utils.config import settings

        config = settings
    if not enabled(config):
        return "disabled"
    provider = commissions.configure(config)
    supplied = now is not None
    now = now or utcnow()
    event_ident = UUID(str(event_id))
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_ident)
        if not event or event.event_type != EVENT or event.status != "completed":
            return "irrelevant"
        ident = UUID(event.refs["poll_id"])
        stub = db.get(Poll, ident)
        if not stub or stub.event_id != event.id or stub.state == "review":
            return "stale"
        try:
            row, order_ref, reference = context(db, ident, config)
        except (ValueError, HTTPException):
            hold(db, stub, "commission_poll_binding_review", now)
            return "review"
        if row.state == "ready":
            return "deferred"
        if row.lease_until and row.lease_until > now:
            return "busy"
        if row.monitor_until <= now:
            hold(db, row, "commission_poll_window_elapsed", now)
            return "review"
        if row.attempts >= config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
            hold(db, row, "commission_poll_read_limit", now)
            return "review"
        lease, due = budget.reserve(db, config, now=now)
        if lease is None:
            row.state, row.next_at = "ready", due
            return "deferred"
        claim = uuid4()
        row.claim_id, row.lease_until = (
            claim,
            now + timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS),
        )
        row.next_at = row.lease_until
        row.attempts += 1
        attempt_id = row.attempt_id
    owned = adapter is None
    api = adapter or StagingAPI(provider)
    record, cooldown = None, 0
    try:
        try:
            record = await asyncio.wait_for(
                api.transaction(reference), config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS
            )
        except PaylukAPIUnavailable as exc:
            cooldown = exc.retry_after
        except (TimeoutError, ValueError):
            cooldown = 60
        except Exception:  # noqa: BLE001 - provider exceptions must not enter logs or evidence
            cooldown = 60
        finished = now if supplied else utcnow()
        with factory.begin() as db:
            attempt = db.get(PaymentAttempt, attempt_id)
            order = db.get(CheckoutOrder, attempt.order_id)
            locked_historical_attempt(db, order.buyer_id, attempt.id)
            row = db.get(Poll, ident, with_for_update=True)
            if row.claim_id != claim or row.event_id != event_ident:
                return "stale"
            row.claim_id = row.lease_until = None
            if record is None:
                row.state, row.reason = "ready", "commission_provider_unavailable"
                row.next_at = finished + timedelta(
                    seconds=max(cooldown, config.PAYLUK_API_MIN_INTERVAL_SECONDS)
                )
                if row.attempts >= config.PAYLUK_VERIFICATION_MAX_ATTEMPTS:
                    hold(db, row, "commission_poll_read_limit", finished)
                return row.state
            try:
                _, current_ref, current_tx = context(db, ident, config)
                if (current_ref, current_tx) != (order_ref, reference):
                    raise ValueError("Changed source")
                if (
                    not isinstance(record, CanonicalRecord)
                    or not isinstance(record.data, dict)
                    or record.data.get("id") != row.provider_id
                ):
                    raise ValueError("Changed provider identity")
                raw = canonical(record.data).encode()
                if len(raw) > 262144:
                    raise ValueError("Commission response too large")
                row.observed_at, row.record_digest = (
                    finished,
                    hashlib.sha256(raw).hexdigest(),
                )
                row.encrypted_record = seal(raw, aad(row), config)
                result = commissions.apply_record(
                    db, order_ref, reference, record, config, finished
                )
                if result["state"] not in {"recorded", "waiver_due"}:
                    raise ValueError("Commission needs review")
            except (ValueError, TypeError, KeyError, HTTPException):
                from api.infrastructure.payluk_commission_updates import retain_review

                proof = (
                    record.data
                    if isinstance(record, CanonicalRecord)
                    else {"kind": "invalid_commission_poll_response"}
                )
                raw = canonical(proof).encode()
                retain_review(
                    db,
                    row.attempt_id,
                    row.provider_id,
                    hashlib.sha256(raw).hexdigest(),
                    proof,
                    config,
                    finished,
                )
                hold(db, row, "commission_poll_outcome_review", finished)
                return "review"
            if row.monitor_until <= finished:
                hold(db, row, "commission_poll_window_elapsed", finished)
                return "review"
            row.state, row.reason, row.attempts = "ready", None, 0
            row.checked_at = finished
            row.fresh_until = min(
                row.monitor_until,
                finished
                + timedelta(
                    seconds=config.PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS
                ),
            )
            row.next_at = finished + timedelta(
                seconds=config.PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS
            )
            return "ready"
    finally:
        try:
            budget.release(
                factory,
                config,
                lease,
                retry_after=cooldown,
                now=now if supplied else None,
            )
        finally:
            if owned:
                await api.close()
