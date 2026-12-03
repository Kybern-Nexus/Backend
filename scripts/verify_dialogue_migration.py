"""Reversible P-02 migration verification in a disposable synthetic database."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "p02_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name

from api.v1.utils.config import settings
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from alembic.config import Config
from alembic import command

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert "pricepal_conversation_turns" in inspect(conn).get_table_names()
        assert "marts_model_route_runs" in inspect(conn).get_table_names()
        assert {"message_id", "deadline_at", "fence", "result"} <= {
            c["name"] for c in inspect(conn).get_columns("marts_model_route_runs")
        }
        assert "pricepal" in next(
            c["sqltext"]
            for c in inspect(conn).get_check_constraints("store_conversation_messages")
            if c["name"] == "ck_conversation_author"
        )
        assert {
            "message_id",
            "reserved_microusd",
            "fence",
            "input_tokens",
            "output_tokens",
            "thinking_tokens",
            "input_rate_microusd",
            "output_rate_microusd",
        } <= {
            c["name"] for c in inspect(conn).get_columns("pricepal_model_invocations")
        }
        assert {"ix_model_invocation_created", "ix_model_invocation_retention"} <= {
            index["name"] for index in inspect(conn).get_indexes("pricepal_model_invocations")
        }
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM pg_trigger WHERE tgname='advance_conversation_activity'"
                )
            )
            == 1
        )
    command.downgrade(cfg, "p03b821ed563c")
    with scratch.connect() as conn:
        assert "pricepal_model_invocations" not in inspect(conn).get_table_names()
        assert "pricepal_conversation_turns" not in inspect(conn).get_table_names()
        assert "marts_model_route_runs" not in inspect(conn).get_table_names()
        assert "message_version" not in {
            c["name"] for c in inspect(conn).get_columns("store_conversations")
        }
    command.upgrade(cfg, "head")
    print(
        "PASS: empty -> head -> p03b821ed563c -> head; activity fence, budget ledger and usage columns verified"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
