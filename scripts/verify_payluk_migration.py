"""Disposable database: fresh upgrade, rollback guard and empty roundtrip."""

import os
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "payluk_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from api.v1.utils.config import settings

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "r02a20261112a")
    command.upgrade(cfg, "head")
    intake_id = uuid4()
    with scratch.begin() as connection:
        tables = inspect(connection)
        assert "encrypted_profile" in {v["name"] for v in tables.get_columns("payluk_customer_bindings")}
        assert {"ix_payluk_intake_pending", "ix_payluk_intake_semantic"} <= {v["name"] for v in tables.get_indexes("payluk_webhook_intake")}
        connection.execute(text("""
            INSERT INTO payluk_webhook_intake
            (id,environment,merchant_id,event,semantic_key,payload_digest,encrypted_payload,state,duplicates,created_at,last_seen_at)
            VALUES (:id,'test',1,'escrow.created',:digest,:digest,'synthetic-encrypted-fixture','pending',0,NOW(),NOW())
        """), {"id": intake_id, "digest": "0" * 64})
        connection.execute(text("""
            INSERT INTO payluk_verifications
            (id,intake_id,state,attempts,created_at,updated_at)
            VALUES (:id,:intake,'queued',0,NOW(),NOW())
        """), {"id": uuid4(), "intake": intake_id})
    try:
        command.downgrade(cfg, "c02d20261113a")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated verification provenance must block downgrade")
    with scratch.begin() as connection:
        assert connection.scalar(text("SELECT count(*) FROM payluk_verifications")) == 1
        connection.execute(text("DELETE FROM payluk_verifications"))
    try:
        command.downgrade(cfg, "r02a20261112a")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated Payluk provenance must block downgrade")
    with scratch.begin() as connection:
        assert connection.scalar(text("SELECT count(*) FROM payluk_webhook_intake")) == 1
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(cfg).get_current_head()
        # Only this script's disposable fixture database is ever cleared.
        connection.execute(text("DELETE FROM payluk_webhook_intake"))
    command.downgrade(cfg, "r02a20261112a")
    command.upgrade(cfg, "head")
    print("PASS: fresh upgrade, indexes/profile encryption column, empty roundtrip and both populated rollback guards")
finally:
    scratch.dispose()
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
