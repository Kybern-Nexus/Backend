"""Frozen index predicates, actual installed validity and private large-backlog plans."""

# ruff: noqa: F811 - imported pytest fixture is named by test parameters
import json
import os
import subprocess
import sys
from importlib import import_module
from types import SimpleNamespace

import pytest
from sqlalchemy import String, column, select, text, values

from api.infrastructure.jobs.routing import LANES, lane_condition
from scripts.profile_outbox_queries import profile
from verification.test_durable_jobs import work  # noqa: F401

pytestmark = pytest.mark.integration
FROZEN = import_module(
    "api.v1.database.migrations.versions.r02a20261112a_outbox_lane_indexes"
).PREDICATES


@pytest.mark.parametrize("rows,samples", [(999, 1), (100001, 1), (1000, 0), (1000, 11)])
def test_profile_limits_fail_before_connecting(tmp_path, monkeypatch, rows, samples):
    monkeypatch.setenv("TEST_DB_HOST", "production.example")
    with pytest.raises(ValueError, match="rows"):
        profile(
            SimpleNamespace(rows=rows, samples=samples, output=tmp_path / "report.json")
        )


def test_profile_refuses_production_target(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_DB_HOST", "production.example")
    with pytest.raises(RuntimeError, match="loopback"):
        profile(SimpleNamespace(rows=1000, samples=1, output=tmp_path / "report.json"))


def test_frozen_index_predicates_match_current_routing_for_every_status(work):
    kinds = [
        "system.health",
        "dialogue.respond",
        "notifications.email",
        "commerce.receipt.remind_first",
        "commerce.receipt.remindx",
        "catalog.project",
        "catalog.project_extra",
        "system.dead_letter",
        "system.dead_letter_extra",
    ]
    cases = values(
        column("event_type", String), column("status", String), name="cases"
    ).data(
        [
            (kind, state)
            for kind in kinds
            for state in ["pending", "published", "completed", "dead"]
        ]
    )
    assert set(FROZEN) == set(LANES), (
        "Routing changes require an index migration and updated frozen target"
    )
    with work[0]() as db:
        for lane in LANES:
            frozen = set(db.execute(select(cases).where(text(FROZEN[lane]))).all())
            current = set(
                db.execute(
                    select(cases).where(
                        cases.c.status.in_(["pending", "published"]),
                        lane_condition(cases.c.event_type, lane),
                    )
                ).all()
            )
            assert frozen == current


def test_installed_lane_indexes_are_valid_ready_and_ordered(work):
    with work[0]() as db:
        rows = db.execute(
            text(
                "SELECT c.relname, i.indisvalid, i.indisready, pg_get_indexdef(c.oid,1,true), pg_get_indexdef(c.oid,2,true) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid WHERE i.indrelid='outbox_events'::regclass AND c.relname=ANY(:names)"
            ),
            {"names": ["ix_outbox_lane_" + lane for lane in LANES]},
        ).all()
    assert len(rows) == len(LANES)
    assert all(
        valid and ready and first == "available_at" and second == "id"
        for _, valid, ready, first, second in rows
    )


def test_private_backlog_probe_uses_frozen_indexes_without_cross_lane_filtering(
    tmp_path,
):
    output = tmp_path / "query-plan.json"
    child = subprocess.run(
        [
            sys.executable,
            "scripts/profile_outbox_queries.py",
            "--rows",
            "10000",
            "--samples",
            "1",
            "--output",
            str(output),
        ],
        env=dict(os.environ),
        check=False,
        capture_output=True,
        timeout=60,
    )
    assert child.returncode == 0, (
        "Private query-plan probe failed; inspect isolated service readiness"
    )
    data = json.loads(output.read_text())
    assert data["temporary_table_dropped"]
    assert data["generic_indexes"]["critical"]["rows_removed_by_filter"] >= 10000
    for lane in LANES:
        assert "probe_lane_" + lane in data["lane_indexes"][lane]["indexes"]
        assert data["lane_indexes"][lane]["rows_removed_by_filter"] == 0
