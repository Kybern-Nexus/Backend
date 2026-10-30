"""Disposable return arrangement schema upgrade/rollback; no developer data."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "t05_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM pg_trigger WHERE tgname IN ('scoped_return_event','immutable_return_event')"
                )
            )
            == 2
        )
    command.downgrade(cfg, "t04g20261029g")
    with scratch.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM information_schema.tables WHERE table_name='commerce_return_events'"
                )
            )
            == 0
        )
    command.upgrade(cfg, "head")
    print(
        "PASS: return schema upgrade, audit/scope guards, empty rollback and re-upgrade"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
