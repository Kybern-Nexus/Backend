"""Persistent indexing loop/CLI; network failures never discard projection intent."""

import argparse
from pathlib import Path
import signal
import threading
import time


def main():
    from main import app  # noqa: F401 - register all domain model mappings
    from api.v1.database.db import SessionLocal
    from api.v1.utils.config import settings
    from api.infrastructure.diagnostics import configure_logging
    from api.infrastructure.telemetry import configure, shutdown, span, observe
    from .adapter import Elasticsearch
    from . import pipeline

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
        while not stop.is_set():
            started = time.monotonic()
            outcome = "failed"
            try:
                with span("search.project"):
                    for _ in range(settings.SEARCH_BATCH_SIZE):
                        if not pipeline.step(SessionLocal, adapter):
                            break
                outcome = "completed"
            except Exception:
                pass  # durable lease/retry state carries sanitized failure
            observe("search.project", outcome, time.monotonic() - started)
            from api.infrastructure import telemetry

            if telemetry._runtime:
                from sqlalchemy import select, func
                from .models import SearchState
                from api.infrastructure.jobs.models import utcnow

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
            Path("/tmp/martsplaza-search-heartbeat").touch()
            stop.wait(settings.SEARCH_POLL_SECONDS)
    finally:
        adapter.close()
        shutdown()


if __name__ == "__main__":
    main()
