"""Bounded read-only counts/ages; no customer, merchant, money or payload labels."""

from time import perf_counter
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from api.infrastructure import telemetry
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_execution_models import PaylukVerification

BUCKETS = (("intake", "pending"), ("intake", "review"), ("intake", "ignored")) + tuple(
    ("verification", state) for state in ("queued", "running", "retry", "review", "dead", "expired_lease")
)


def snapshot(db, merchant_id, *, now=None):
    now = now or utcnow()
    values = {}
    for operation, model, source, timestamp in [
        ("intake", PaylukWebhookIntake, PaylukWebhookIntake.__table__, PaylukWebhookIntake.created_at),
        ("verification", PaylukVerification, PaylukVerification.__table__.join(PaylukWebhookIntake.__table__, PaylukVerification.intake_id == PaylukWebhookIntake.id), PaylukVerification.updated_at),
    ]:
        states = [state for op, state in BUCKETS if op == operation]
        expressions = []
        for state in states:
            condition = (model.state == "running") & (model.lease_until <= now) if state == "expired_lease" else model.state == state
            expressions.extend([func.count().filter(condition), func.min(timestamp).filter(condition)])
        row = db.execute(select(*expressions).select_from(source).where(
            PaylukWebhookIntake.environment == "test", PaylukWebhookIntake.merchant_id == merchant_id,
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
            values = snapshot(db, config.PAYLUK_MERCHANT_ID)
        runtime.payluk_work = values
        runtime.payluk_collection_ok, runtime.payluk_updated_at = True, perf_counter()
        return True
    except (SQLAlchemyError, ValueError, RuntimeError, LookupError, TypeError):
        runtime.payluk_work, runtime.payluk_collection_ok = {}, False
        return False
