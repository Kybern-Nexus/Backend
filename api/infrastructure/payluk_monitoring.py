"""Bounded read-only counts/ages; no customer, merchant, money or payload labels."""

from datetime import timedelta
from time import perf_counter

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from api.infrastructure import telemetry
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_capture_models import (
    PaylukCaptureApplication,
    PaylukCaptureCheckpoint,
)
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_session_models import PaylukSessionDispatch
from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll

BUCKETS = (("intake", "pending"), ("intake", "review"), ("intake", "ignored")) + tuple(
    ("verification", state) for state in ("queued", "running", "retry", "review", "dead", "expired_lease")
) + tuple(("session", state) for state in ("submitting", "created", "unknown", "rejected", "review", "expired_claim")) + tuple(
    ("escrow", state) for state in ("submitting", "received", "verifying", "bound", "unknown", "review", "expired_claim", "expired_read")) + tuple(
    ("capture", state) for state in ("pending", "reading", "verified", "review", "expired_lease")) + tuple(
    ("application", state) for state in ("queued", "applied", "recovery", "review")) + tuple(
    ("settlement_poll", state) for state in ("ready", "reading", "review", "expired_lease"))


def snapshot(db, merchant_id, *, now=None, lease_seconds=60, environment="test"):
    now = now or utcnow()
    values = {}
    for operation, model, source, timestamp, scope in [
        ("intake", PaylukWebhookIntake, PaylukWebhookIntake.__table__, PaylukWebhookIntake.created_at, PaylukWebhookIntake),
        ("verification", PaylukVerification, PaylukVerification.__table__.join(PaylukWebhookIntake.__table__, PaylukVerification.intake_id == PaylukWebhookIntake.id), PaylukVerification.updated_at, PaylukWebhookIntake),
        ("session", PaylukSessionDispatch, PaylukSessionDispatch.__table__.join(PaylukOrderBinding.__table__, PaylukSessionDispatch.attempt_id == PaylukOrderBinding.attempt_id), PaylukSessionDispatch.submitted_at, PaylukOrderBinding),
        ("escrow", PaylukEscrowDispatch, PaylukEscrowDispatch.__table__, PaylukEscrowDispatch.submitted_at, PaylukEscrowDispatch),
        ("capture", PaylukCaptureCheckpoint, PaylukCaptureCheckpoint.__table__.join(PaylukOrderBinding.__table__, PaylukCaptureCheckpoint.attempt_id==PaylukOrderBinding.attempt_id), PaylukCaptureCheckpoint.created_at, PaylukOrderBinding),
        ("application", PaylukCaptureApplication, PaylukCaptureApplication.__table__.join(PaylukOrderBinding.__table__, PaylukCaptureApplication.attempt_id==PaylukOrderBinding.attempt_id), PaylukCaptureApplication.updated_at, PaylukOrderBinding),
        ("settlement_poll", PaylukSettlementPoll, PaylukSettlementPoll.__table__.join(PaylukOrderBinding.__table__, PaylukSettlementPoll.attempt_id==PaylukOrderBinding.attempt_id), PaylukSettlementPoll.created_at, PaylukOrderBinding),
    ]:
        states = [state for op, state in BUCKETS if op == operation]
        expressions = []
        for state in states:
            if state == "expired_lease":
                condition = (model.state == ("reading" if operation in {"capture", "settlement_poll"} else "running")) & (model.lease_until <= now)
            elif state == "expired_read":
                condition = (model.state == "verifying") & (model.read_until <= now)
            elif state == "expired_claim":
                condition = (model.state == "submitting") & (model.submitted_at <= now - timedelta(seconds=lease_seconds))
            else:
                condition = model.state == state
            expressions.extend([func.count().filter(condition), func.min(timestamp).filter(condition)])
        row = db.execute(select(*expressions).select_from(source).where(
            scope.environment == environment, scope.merchant_id == merchant_id,
        )).one()
        for i, state in enumerate(states):
            values[operation, state] = (int(row[i * 2]), max(0, (now - row[i * 2 + 1]).total_seconds()) if row[i * 2 + 1] else 0)
    return values


def refresh(factory, runtime, config):
    if runtime is None:
        return False
    if not (config.PAYLUK_STAGING_WEBHOOK_ENABLED or config.PAYLUK_STAGING_RECONCILIATION_ENABLED):
        runtime.payluk_work, runtime.payluk_collection_ok, runtime.payluk_updated_at = {}, None, None
        return False
    try:
        with telemetry.span("payluk.collect"), factory.begin() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(text("SELECT set_config('statement_timeout', :timeout, true)"), {"timeout": str(config.FINANCE_METRICS_QUERY_TIMEOUT_MS)})
            values = snapshot(db, config.PAYLUK_MERCHANT_ID, lease_seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS, environment=provider_environment(config))
        runtime.payluk_work = values
        runtime.payluk_collection_ok, runtime.payluk_updated_at = True, perf_counter()
        return True
    except (SQLAlchemyError, ValueError, RuntimeError, LookupError, TypeError):
        runtime.payluk_work, runtime.payluk_collection_ok = {}, False
        return False
