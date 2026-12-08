"""Persistent indexing loop/CLI; network failures never discard projection intent."""

import argparse
import signal
import threading
import time
from pathlib import Path


def main():
    from api.infrastructure.diagnostics import configure_logging
    from api.infrastructure.telemetry import configure, observe, shutdown, span
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings
    from main import app  # noqa: F401 - register all domain model mappings

    from . import pipeline
    from .adapter import Elasticsearch

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "operation",
        choices=["run", "rebuild", "reconcile", "init"],
        default="run",
        nargs="?",
    )
    args = parser.parse_args()
    configure_logging()
    configure(settings)
    adapter = Elasticsearch(settings)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        pipeline.ensure(SessionLocal, adapter)
        if args.operation == "rebuild":
            pipeline.rebuild(SessionLocal, adapter)
            return
        if args.operation == "reconcile":
            pipeline.reconcile(SessionLocal, adapter)
            return
        if args.operation == "init":
            return
        delay = settings.SEARCH_POLL_SECONDS
        next_metrics = 0
        while not stop.is_set():
            started = time.monotonic()
            outcome = "failed"
            processed = 0
            try:
                with span("search.project"):
                    for _ in range(settings.SEARCH_BATCH_SIZE):
                        if not pipeline.step(SessionLocal, adapter):
                            break
                        processed += 1
                outcome = "completed"
            except Exception:
                pass  # durable lease/retry state carries sanitized failure
            observe("search.project", outcome, time.monotonic() - started)
            from api.infrastructure import telemetry

            if telemetry._runtime and time.monotonic() >= next_metrics:
                from sqlalchemy import func, select

                from api.infrastructure.jobs.models import utcnow

                from .models import SearchState

                with SessionLocal() as db:
                    count, oldest = db.execute(
                        select(func.count(), func.min(SearchState.changed_at)).where(
                            SearchState.indexed_revision < SearchState.revision
                        )
                    ).one()
                telemetry._runtime.search_backlog = {
                    "pending": count,
                    "oldest": max(0, (utcnow() - oldest).total_seconds())
                    if oldest
                    else 0,
                }
                next_metrics = (
                    time.monotonic() + settings.BACKGROUND_METRICS_INTERVAL_SECONDS
                )
            Path("/tmp/martsplaza-search-heartbeat").touch()
            delay = (
                settings.SEARCH_POLL_SECONDS
                if processed
                else min(
                    max(
                        settings.SEARCH_POLL_SECONDS, settings.SEARCH_IDLE_POLL_SECONDS
                    ),
                    delay * 2,
                )
            )
            stop.wait(delay)
    finally:
        adapter.close()
        shutdown()


if __name__ == "__main__":
    main()
