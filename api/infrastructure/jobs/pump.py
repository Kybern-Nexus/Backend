"""Poll persisted deadlines and outbox; safe to run multiple dispatchers."""

import argparse
import logging
import signal
import threading
import time
from pathlib import Path

from api.infrastructure.jobs.broker import ConfirmedPublisher
from api.infrastructure.jobs.publication import LanePublishers
from api.infrastructure.jobs.routing import LANES
from api.infrastructure.jobs.service import promote_deadlines
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings

HEARTBEAT = Path("/tmp/martsplaza-outbox-heartbeat")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--health", action="store_true")
    args = parser.parse_args()
    if args.health:
        files = [
            HEARTBEAT,
            *(HEARTBEAT.with_name(HEARTBEAT.name + "-" + lane) for lane in LANES),
        ]
        raise SystemExit(
            0
            if all(
                path.exists()
                and time.time() - path.stat().st_mtime
                < max(30, settings.OUTBOX_POLL_SECONDS * 3)
                for path in files
            )
            else 1
        )
    from api.infrastructure.diagnostics import configure_logging
    from api.infrastructure.telemetry import configure, shutdown
    from api.infrastructure.worker import app, policy

    configure_logging()
    configure(settings)
    next_metrics = 0
    next_commerce_cleanup = 0
    next_reservation_sweep = 0
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *args: stopped.set())
    signal.signal(signal.SIGINT, lambda *args: stopped.set())
    publisher = ConfirmedPublisher(app, settings)
    lanes = LanePublishers(
        SessionLocal,
        publisher,
        batch_size=settings.OUTBOX_LANE_BATCH_SIZE,
        poll_seconds=settings.OUTBOX_POLL_SECONDS,
        idle_poll_seconds=settings.OUTBOX_IDLE_POLL_SECONDS,
        idle_poll_by_lane={
            lane: settings.OUTBOX_INTERACTIVE_IDLE_POLL_SECONDS
            for lane in ("critical", "dialogue")
        },
        policy=policy,
        progress=lambda lane: HEARTBEAT.with_name(HEARTBEAT.name + "-" + lane).touch(),
    ).start()
    delay = settings.OUTBOX_POLL_SECONDS
    try:
        while not stopped.is_set():
            promoted = 0
            try:
                promoted = promote_deadlines(
                    SessionLocal, limit=settings.OUTBOX_BATCH_SIZE, policy=policy
                )
                if time.monotonic() >= next_metrics:
                    from api.infrastructure import telemetry
                    from api.infrastructure.jobs.monitoring import (
                        refresh as refresh_outbox,
                    )

                    if telemetry._runtime:
                        refresh_outbox(
                            SessionLocal,
                            telemetry._runtime,
                            timeout_ms=settings.OUTBOX_METRICS_QUERY_TIMEOUT_MS,
                        )
                    from api.modules.dialogue.provider import configured_limits
                    from api.modules.dialogue.usage import prune_results, snapshot

                    with SessionLocal.begin() as db:
                        usage = snapshot(db, configured_limits(settings))
                        prune_results(
                            db,
                            retention_days=settings.PRICEPAL_MODEL_RESULT_RETENTION_DAYS,
                        )
                    if telemetry._runtime:
                        telemetry._runtime.dialogue_usage = usage
                        from api.infrastructure.finance_monitoring import refresh

                        refresh(
                            SessionLocal,
                            telemetry._runtime,
                            timeout_ms=settings.FINANCE_METRICS_QUERY_TIMEOUT_MS,
                        )
                        from api.infrastructure.notification_monitoring import (
                            refresh as refresh_notifications,
                        )

                        refresh_notifications(
                            SessionLocal,
                            telemetry._runtime,
                            timeout_ms=settings.FINANCE_METRICS_QUERY_TIMEOUT_MS,
                        )
                        from api.infrastructure.payluk_monitoring import (
                            refresh as refresh_payluk,
                        )

                        refresh_payluk(SessionLocal, telemetry._runtime, settings)
                    next_metrics = (
                        time.monotonic() + settings.BACKGROUND_METRICS_INTERVAL_SECONDS
                    )
                if (
                    settings.COMMERCE_RETENTION_ENABLED
                    and time.monotonic() >= next_commerce_cleanup
                ):
                    from api.modules.commerce.retention import cleanup

                    with SessionLocal.begin() as db:
                        result = cleanup(
                            db,
                            retention_days=settings.COMMERCE_RETENTION_DAYS,
                            limit=settings.COMMERCE_RETENTION_BATCH_SIZE,
                            dry_run=False,
                        )
                    logging.getLogger(__name__).info(
                        "Checkout retention removed %s unpaid orders and %s reviews",
                        result["unpaid_orders"],
                        result["reviews"],
                    )
                    next_commerce_cleanup = (
                        time.monotonic() + settings.COMMERCE_RETENTION_INTERVAL_SECONDS
                    )
                if time.monotonic() >= next_reservation_sweep:
                    from api.infrastructure.payluk_reconciliation import (
                        sweep as sweep_payluk,
                    )

                    sweep_payluk(SessionLocal, settings)
                    from api.modules.shipping.tracking import sweep as sweep_shipping

                    sweep_shipping(SessionLocal, settings)
                    from api.modules.commerce.packaging_sla import (
                        sweep as sweep_packaging_sla,
                    )

                    sweep_packaging_sla(SessionLocal, settings)
                    from api.modules.commerce.reservations import expire_due

                    with SessionLocal.begin() as db:
                        from api.modules.commerce.orders import expire_unpaid
                        from api.modules.commerce.payments import reconcile_due

                        reconcile_due(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                        expire_unpaid(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                        expire_due(db, limit=settings.STOCK_RESERVATION_BATCH_SIZE)
                    next_reservation_sweep = (
                        time.monotonic() + settings.STOCK_RESERVATION_SWEEP_SECONDS
                    )
                HEARTBEAT.touch()
            except Exception as exc:
                logging.getLogger(__name__).error(
                    "Dispatcher iteration failed: %s", type(exc).__name__
                )
            delay = (
                settings.OUTBOX_POLL_SECONDS
                if promoted
                else min(
                    max(
                        settings.OUTBOX_POLL_SECONDS, settings.OUTBOX_IDLE_POLL_SECONDS
                    ),
                    delay * 2,
                )
            )
            stopped.wait(delay)
    finally:
        if not lanes.close():
            logging.getLogger(__name__).error(
                "Outbox publication shutdown timed out; durable recovery remains required"
            )
        shutdown()


if __name__ == "__main__":
    main()
