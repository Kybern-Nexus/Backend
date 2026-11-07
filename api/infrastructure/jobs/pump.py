"""Poll persisted deadlines and outbox; safe to run multiple dispatchers."""

import argparse
import logging
import signal
import threading
import time
from pathlib import Path

from api.infrastructure.jobs.broker import ConfirmedPublisher
from api.infrastructure.jobs.service import promote_deadlines, publish_due
from api.infrastructure.worker import app, policy
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings

HEARTBEAT = Path("/tmp/martsplaza-outbox-heartbeat")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--health", action="store_true")
    args = parser.parse_args()
    if args.health:
        raise SystemExit(
            0
            if HEARTBEAT.exists()
            and time.time() - HEARTBEAT.stat().st_mtime
            < max(30, settings.OUTBOX_POLL_SECONDS * 3)
            else 1
        )
    from api.infrastructure.diagnostics import configure_logging
    from api.infrastructure.telemetry import configure, shutdown

    configure_logging()
    configure(settings)
    next_metrics = 0
    next_commerce_cleanup = 0
    next_reservation_sweep = 0
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *args: stopped.set())
    signal.signal(signal.SIGINT, lambda *args: stopped.set())
    publisher = ConfirmedPublisher(app, settings)
    while not stopped.is_set():
        try:
            promote_deadlines(
                SessionLocal, limit=settings.OUTBOX_BATCH_SIZE, policy=policy
            )
            publish_due(
                SessionLocal, publisher, limit=settings.OUTBOX_BATCH_SIZE, policy=policy
            )
            if time.monotonic() >= next_metrics:
                from sqlalchemy import func, select

                from api.infrastructure import telemetry
                from api.infrastructure.jobs.models import OutboxEvent, utcnow

                if telemetry._runtime:
                    with SessionLocal() as db:
                        counts = dict(
                            db.execute(
                                select(OutboxEvent.status, func.count()).group_by(
                                    OutboxEvent.status
                                )
                            ).all()
                        )
                        oldest = db.execute(
                            select(func.min(OutboxEvent.available_at)).where(
                                OutboxEvent.status.in_(["pending", "published"]),
                                OutboxEvent.available_at <= utcnow(),
                            )
                        ).scalar()
                    telemetry._runtime.backlog = {
                        **{
                            state: counts.get(state, 0)
                            for state in ("pending", "published", "dead")
                        },
                        "oldest_due_seconds": max(
                            0, (utcnow() - oldest).total_seconds()
                        )
                        if oldest
                        else 0,
                    }
                from api.modules.dialogue.provider import configured_limits
                from api.modules.dialogue.usage import prune_results, snapshot

                with SessionLocal.begin() as db:
                    usage = snapshot(db, configured_limits(settings))
                    prune_results(db, retention_days=settings.PRICEPAL_MODEL_RESULT_RETENTION_DAYS)
                if telemetry._runtime:
                    telemetry._runtime.dialogue_usage = usage
                    from api.infrastructure.finance_monitoring import refresh

                    refresh(
                        SessionLocal, telemetry._runtime,
                        timeout_ms=settings.FINANCE_METRICS_QUERY_TIMEOUT_MS,
                    )
                    from api.infrastructure.notification_monitoring import refresh as refresh_notifications
                    refresh_notifications(SessionLocal, telemetry._runtime, timeout_ms=settings.FINANCE_METRICS_QUERY_TIMEOUT_MS)
                next_metrics = time.monotonic() + settings.OTEL_METRIC_INTERVAL_SECONDS
            if settings.COMMERCE_RETENTION_ENABLED and time.monotonic() >= next_commerce_cleanup:
                from api.modules.commerce.retention import cleanup

                with SessionLocal.begin() as db:
                    result = cleanup(db, retention_days=settings.COMMERCE_RETENTION_DAYS, limit=settings.COMMERCE_RETENTION_BATCH_SIZE, dry_run=False)
                logging.getLogger(__name__).info(
                    "Checkout retention removed %s unpaid orders and %s reviews",
                    result["unpaid_orders"], result["reviews"],
                )
                next_commerce_cleanup = time.monotonic() + settings.COMMERCE_RETENTION_INTERVAL_SECONDS
            if time.monotonic() >= next_reservation_sweep:
                from api.modules.commerce.reservations import expire_due

                with SessionLocal.begin() as db:
                    from api.modules.commerce.orders import expire_unpaid
                    from api.modules.commerce.payments import reconcile_due
                    reconcile_due(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                    expire_unpaid(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                    expire_due(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                next_reservation_sweep = time.monotonic() + settings.STOCK_RESERVATION_SWEEP_SECONDS
            HEARTBEAT.touch()
        except Exception as exc:
            logging.getLogger(__name__).error(
                "Dispatcher iteration failed: %s", type(exc).__name__
            )
        stopped.wait(settings.OUTBOX_POLL_SECONDS)
    shutdown()


if __name__ == "__main__":
    main()
