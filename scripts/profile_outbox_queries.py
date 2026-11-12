"""Profile exact publication SQL on a private temporary backlog, never real jobs."""

import argparse
import json
import math
import os
import statistics
import sys
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment


def profile(args):
    if not 1000 <= args.rows <= 100000 or not 1 <= args.samples <= 10:
        raise ValueError("Use 1000..100000 backlog rows and 1..10 samples")
    os.environ.update(isolated_environment(dict(os.environ)))
    from importlib import import_module

    from sqlalchemy import Index, MetaData, Table, text

    from api.infrastructure.jobs.models import utcnow
    from api.infrastructure.jobs.routing import LANES
    from api.infrastructure.jobs.service import due_publication_query
    from api.v1.database import registry  # noqa: F401 - complete mapper metadata
    from api.v1.database.db import engine

    assert engine.url.database == "backend_verify" and engine.url.host in {
        "127.0.0.1",
        "localhost",
        "::1",
    }
    predicates = import_module(
        "api.v1.database.migrations.versions.r02a20261112a_outbox_lane_indexes"
    ).PREDICATES
    assert set(predicates) == set(LANES)
    now = utcnow()
    result = {
        "scope": "Private temporary warm-cache SQL baseline; not production capacity",
        "backlog_rows": args.rows,
        "samples": args.samples,
    }
    try:
        with engine.connect() as conn, conn.begin():
            result["postgres_version"] = list(conn.dialect.server_version_info)
            conn.execute(text("SET LOCAL statement_timeout='15s'"))
            conn.execute(
                text(
                    "CREATE TEMP TABLE probe_outbox (LIKE outbox_events INCLUDING DEFAULTS INCLUDING CONSTRAINTS) ON COMMIT DROP"
                )
            )
            table = Table("probe_outbox", MetaData(), autoload_with=conn)
            Index("probe_original_pk", table.c.id, unique=True).create(conn)
            Index("probe_original_due", table.c.status, table.c.available_at).create(
                conn
            )
            for start in range(0, args.rows, 5000):
                conn.execute(
                    table.insert(),
                    [
                        {
                            "id": uuid4(),
                            "event_type": "notifications.email",
                            "refs": {},
                            "available_at": now - timedelta(minutes=2),
                            "max_attempts": 5,
                        }
                        for _ in range(min(5000, args.rows - start))
                    ],
                )
            conn.execute(
                table.insert(),
                [
                    {
                        "id": uuid4(),
                        "event_type": kind,
                        "refs": {},
                        "available_at": now - timedelta(seconds=1),
                        "max_attempts": 5,
                    }
                    for kind in [
                        "system.health",
                        "dialogue.respond",
                        "catalog.project",
                        "system.dead_letter",
                    ]
                ],
            )
            conn.execute(text("ANALYZE probe_outbox"))

            def measure():
                measured = {}
                for lane in LANES:
                    compiled = due_publication_query(now, lane).compile(
                        engine, compile_kwargs={"render_postcompile": True}
                    )
                    sql = str(compiled).replace("outbox_events", "probe_outbox")
                    observations = [
                        conn.exec_driver_sql(
                            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql,
                            compiled.params,
                        ).scalar_one()[0]
                        for _ in range(args.samples)
                    ]
                    last = observations[-1]
                    indexes, removed = [], []

                    def walk(node, indexes=indexes, removed=removed):
                        if "Index Name" in node:
                            indexes.append(node["Index Name"])
                        removed.append(node.get("Rows Removed by Filter", 0))
                        for child in node.get("Plans", []):
                            walk(child, indexes, removed)

                    walk(last["Plan"])
                    values = sorted(item["Execution Time"] for item in observations)
                    measured[lane] = {
                        "p50_ms": statistics.median(values),
                        "p95_ms": values[max(0, math.ceil(len(values) * 0.95) - 1)],
                        "indexes": indexes,
                        "rows_removed_by_filter": sum(removed),
                        "plan": last,
                    }
                return measured

            result["generic_indexes"] = measure()
            for lane in LANES:
                Index(
                    "probe_lane_" + lane,
                    table.c.available_at,
                    table.c.id,
                    postgresql_where=text(predicates[lane]),
                ).create(conn)
            conn.execute(text("ANALYZE probe_outbox"))
            result["lane_indexes"] = measure()
        result["temporary_table_dropped"] = True
    finally:
        engine.dispose()
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"rows": args.rows, "temporary_table_dropped": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=50000)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    profile(parser.parse_args())
