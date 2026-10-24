"""Disposable C-01 migration round-trip; populated carts must block downgrade."""

import os
from uuid import uuid4
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "cart_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    with scratch.begin() as conn:
        assert "commerce_carts" in inspect(conn).get_table_names()
        conn.execute(
            text(
                "INSERT INTO commerce_carts(owner_id,items) VALUES (:owner, CAST(:items AS JSONB))"
            ),
            {"owner": str(uuid4()), "items": '[{"synthetic":true}]'},
        )
    try:
        command.downgrade(cfg, "p02e376dca18b")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated durable carts must block destructive downgrade")
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_carts")) == 1
        assert (
            conn.scalar(text("SELECT version_num FROM alembic_version"))
            == ScriptDirectory.from_config(cfg).get_current_head()
        )
        conn.execute(text("DELETE FROM commerce_carts"))
    command.downgrade(cfg, "p02e376dca18b")
    with scratch.connect() as conn:
        assert "commerce_carts" not in inspect(conn).get_table_names()
    command.upgrade(cfg, "head")
    print(
        "PASS: empty -> head; populated cart blocks downgrade without losing data; empty -> previous head -> head"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
