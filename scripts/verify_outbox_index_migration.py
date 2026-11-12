"""Round-trip only the outbox index revision on the isolated verification DB."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment


def verify(output):
    os.environ.update(isolated_environment(dict(os.environ)))
    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import text

    from api.v1.database.db import engine

    assert engine.url.database == "backend_verify" and engine.url.host in {
        "127.0.0.1",
        "localhost",
        "::1",
    }
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "api/v1/database/migrations"))
    target, previous = "r02a20261112a", "r01a20261108a"
    assert ScriptDirectory.from_config(config).get_current_head() == target, (
        "Refuse to downgrade an unrelated/newer schema"
    )
    names = {
        "ix_outbox_lane_" + lane
        for lane in ["critical", "dialogue", "notifications", "search", "dead_letter"]
    }

    def indexes():
        with engine.connect() as conn:
            return {
                row[0]: bool(row[1] and row[2])
                for row in conn.execute(
                    text(
                        "SELECT c.relname, i.indisvalid, i.indisready FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid WHERE i.indrelid='outbox_events'::regclass AND c.relname=ANY(:names)"
                    ),
                    {"names": list(names)},
                )
            }

    with engine.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == target
    assert indexes() == dict.fromkeys(names, True)
    command.downgrade(config, previous)
    try:
        assert indexes() == {}, "Index downgrade did not remove only its target indexes"
    finally:
        command.upgrade(config, target)
    assert indexes() == dict.fromkeys(names, True)
    output.write_text(
        json.dumps(
            {
                "database": "backend_verify",
                "revision": target,
                "downgrade_removed_indexes": True,
                "upgrade_restored_valid_indexes": True,
                "index_count": 5,
            },
            indent=2,
        )
        + "\n"
    )
    engine.dispose()
    print("Isolated outbox-index downgrade/upgrade passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    verify(parser.parse_args().output)
