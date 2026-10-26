"""Disposable promotion migration roundtrip and populated rollback protection."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "promos_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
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
    command.downgrade(cfg, "c01e20261026e")
    command.upgrade(cfg, "head")
    with scratch.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users(id,first_name,last_name,email,is_active) VALUES(:id,'Synthetic','Promotion','promotion-migration@example.com',true)"
            ),
            {"id": (owner := uuid4())},
        )
        conn.execute(
            text(
                "INSERT INTO stores(id,owner_id,store_name,location,address,store_status) VALUES(:id,:owner,'Synthetic promotion','Synthetic','Synthetic','ACTIVE')"
            ),
            {"id": (store := uuid4()), "owner": owner},
        )
        conn.execute(
            text(
                "INSERT INTO store_promotion_settings(store_id,config) VALUES(:id,'{}')"
            ),
            {"id": store},
        )
    try:
        command.downgrade(cfg, "c01e20261026e")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated promotion settings must block downgrade")
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM store_promotion_settings")) == 1
        conn.execute(text("DELETE FROM stores"))
        assert conn.scalar(text("SELECT count(*) FROM store_promotion_settings")) == 0
    command.downgrade(cfg, "c01e20261026e")
    command.upgrade(cfg, "head")
    print(
        "PASS: fresh/empty promotion roundtrip, populated rollback guard and store cascade"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
