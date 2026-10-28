"""Read-only global workflow health; never financial authority or per-merchant metrics."""

from time import perf_counter

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from api.infrastructure import telemetry
from api.infrastructure.jobs.models import utcnow

# Deliberately closed vocabulary, independent of database/provider-supplied strings.
BUCKETS = (
    ("payout", "queued"),
    ("payout", "waiting_provider"),
    ("payout", "uncertain"),
    ("payout", "needs_review"),
    ("payout", "restoration_pending"),
    ("payout", "expired_lease"),
    ("release", "queued"),
    ("release", "waiting_provider"),
    ("release", "uncertain"),
    ("release", "needs_review"),
    ("release", "expired_lease"),
    ("review", "needs_review"),
    ("review", "financial_hold"),
    ("receipt", "due_review"),
    ("receipt", "awaiting_notifications"),
)


def aggregate(db, source, columns, *, now, where=None):
    """One bounded aggregate row; no objects, references, amounts or JSON facts."""
    expressions = []
    for _, predicate, timestamp in columns:
        expressions.extend(
            (func.count().filter(predicate), func.min(timestamp).filter(predicate))
        )
    statement = select(*expressions).select_from(source)
    if where is not None:
        statement = statement.where(where)
    row = db.execute(statement).one()
    return {
        key: (
            int(row[index * 2]),
            max(0.0, (now - row[index * 2 + 1]).total_seconds())
            if row[index * 2 + 1]
            else 0.0,
        )
        for index, (key, _, _) in enumerate(columns)
    }


def snapshot(db, *, now=None):
    """Five fixed aggregate queries; collection does not lock or mutate work."""
    from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline
    from api.modules.commerce.execution_models import PayoutDispatch
    from api.modules.commerce.orchestration_models import FinanceCase, ReleaseIntent
    from api.modules.commerce.payout_models import PayoutRequest
    from api.modules.commerce.receipt_models import ReceiptReminder

    now = now or utcnow()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Use an aware diagnostic clock")
    requests = PayoutRequest.__table__.outerjoin(
        PayoutDispatch.__table__,
        PayoutDispatch.payout_id == PayoutRequest.id,
    )
    result = aggregate(
        db,
        requests,
        [
            (
                ("payout", "queued"),
                and_(
                    PayoutRequest.state == "requested",
                    or_(
                        PayoutDispatch.phase.is_(None),
                        PayoutDispatch.phase.in_(["queued", "running"]),
                    ),
                ),
                PayoutRequest.created_at,
            ),
            (
                ("payout", "waiting_provider"),
                PayoutDispatch.phase == "waiting_provider",
                PayoutRequest.created_at,
            ),
            (
                ("payout", "uncertain"),
                PayoutRequest.state.in_(["submitting", "pending", "unknown"]),
                func.coalesce(PayoutRequest.submitted_at, PayoutRequest.created_at),
            ),
            (
                ("payout", "needs_review"),
                or_(
                    PayoutRequest.reconciliation_required.is_(True),
                    PayoutDispatch.phase == "needs_review",
                ),
                PayoutRequest.created_at,
            ),
            (
                ("payout", "restoration_pending"),
                and_(
                    PayoutRequest.state == "failed", PayoutRequest.restored_at.is_(None)
                ),
                func.coalesce(PayoutRequest.last_observed_at, PayoutRequest.created_at),
            ),
            (
                ("payout", "expired_lease"),
                and_(
                    PayoutDispatch.lease_id.is_not(None),
                    PayoutDispatch.lease_until <= now,
                ),
                PayoutDispatch.lease_until,
            ),
        ],
        now=now,
    )
    result.update(
        aggregate(
            db,
            ReleaseIntent.__table__,
            [
                (
                    ("release", "queued"),
                    ReleaseIntent.state == "prepared",
                    ReleaseIntent.created_at,
                ),
                (
                    ("release", "waiting_provider"),
                    ReleaseIntent.state == "waiting_provider",
                    ReleaseIntent.created_at,
                ),
                (
                    ("release", "uncertain"),
                    ReleaseIntent.state.in_(["submitting", "pending", "unknown"]),
                    func.coalesce(ReleaseIntent.submitted_at, ReleaseIntent.created_at),
                ),
                (
                    ("release", "needs_review"),
                    ReleaseIntent.state == "needs_review",
                    ReleaseIntent.created_at,
                ),
                (
                    ("release", "expired_lease"),
                    and_(
                        ReleaseIntent.lease_id.is_not(None),
                        ReleaseIntent.lease_until <= now,
                    ),
                    ReleaseIntent.lease_until,
                ),
            ],
            now=now,
        )
    )
    result.update(
        aggregate(
            db,
            FinanceCase.__table__,
            [
                (
                    ("review", "needs_review"),
                    FinanceCase.state.in_(
                        ["open", "under_review", "awaiting_provider", "held"]
                    ),
                    FinanceCase.created_at,
                ),
                (
                    ("review", "financial_hold"),
                    FinanceCase.financial_hold.is_(True),
                    FinanceCase.created_at,
                ),
            ],
            now=now,
        )
    )
    deadlines = PersistedDeadline.__table__.outerjoin(
        OutboxEvent.__table__,
        OutboxEvent.id == PersistedDeadline.event_id,
    )
    result.update(
        aggregate(
            db,
            deadlines,
            [
                (
                    ("receipt", "due_review"),
                    and_(
                        PersistedDeadline.due_at <= now,
                        or_(
                            PersistedDeadline.status == "pending",
                            and_(
                                PersistedDeadline.status == "emitted",
                                or_(
                                    OutboxEvent.id.is_(None),
                                    OutboxEvent.status != "completed",
                                ),
                            ),
                        ),
                    ),
                    PersistedDeadline.due_at,
                ),
            ],
            now=now,
            where=PersistedDeadline.event_type == "commerce.release.review",
        )
    )
    result.update(
        aggregate(
            db,
            ReceiptReminder.__table__,
            [
                (
                    ("receipt", "awaiting_notifications"),
                    ReceiptReminder.state == "awaiting_notifications",
                    ReceiptReminder.recorded_at,
                ),
            ],
            now=now,
        )
    )
    return result


def refresh(factory, runtime, *, timeout_ms, now=None):
    """Called only by the existing dispatcher tick, never an exporter callback."""
    if runtime is None:
        return False
    if type(timeout_ms) is not int or not 50 <= timeout_ms <= 10000:
        raise ValueError("Use a bounded diagnostic query timeout")
    started = perf_counter()
    outcome = "failed"
    try:
        with telemetry.span("finance.collect"), factory.begin() as db:
            # Separate read-only transaction: never poison a business transaction.
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(
                text("SELECT set_config('statement_timeout', :timeout, true)"),
                {"timeout": str(timeout_ms)},
            )
            values = snapshot(db, now=now)
        runtime.finance_work = {key: values[key] for key in BUCKETS}
        runtime.finance_collection_ok = True
        runtime.finance_updated_at = perf_counter()
        outcome = "completed"
        return True
    except (
        SQLAlchemyError,
        RuntimeError,
        LookupError,
        ValueError,
        TypeError,
        AttributeError,
        ImportError,
    ):
        # Missing migrations, database outages and timeouts are diagnostic failure,
        # not zero business backlog. Do not persist/print exception payloads.
        runtime.finance_work = {}
        runtime.finance_collection_ok = False
        return False
    finally:
        telemetry.observe("finance.collect", outcome, perf_counter() - started)
