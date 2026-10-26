"""Disposable benefit migration proof; never infer activation or lose provenance."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "benefit_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from api.v1.database import registry  # noqa: F401
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "e01c20261025c")
    with Session(scratch) as db, db.begin():
        user = User(
            first_name="Synthetic",
            last_name="Migration",
            email="benefit-migration@example.com",
        )
        db.add(user)
        db.flush()
        db.add(
            Store(
                owner_id=user.id,
                store_name="Synthetic benefit migration",
                location="Synthetic",
                address="Synthetic",
            )
        )
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.execute(
            text(
                "SELECT historical_unknown,activated_at FROM commerce_merchant_activations"
            )
        ).one() == (True, None)
    try:
        command.downgrade(cfg, "e01c20261025c")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Activation provenance must block downgrade")
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM stores")) == 1
        conn.execute(text("DELETE FROM commerce_merchant_activations"))
        conn.execute(
            text(
                "INSERT INTO commerce_waitlist_entries(email_digest,joined_at,source_ref) VALUES(:digest,NOW(),'synthetic migration proof')"
            ),
            {"digest": "0" * 64},
        )
    try:
        command.downgrade(cfg, "e01c20261025c")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Waitlist provenance must block downgrade")
    with scratch.begin() as conn:
        conn.execute(text("DELETE FROM commerce_waitlist_entries"))
    command.downgrade(cfg, "e01c20261025c")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM stores")) == 1
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM commerce_merchant_activations WHERE historical_unknown AND activated_at IS NULL"
                )
            )
            == 1
        )
    print(
        "PASS: fresh upgrade, empty rollback/re-upgrade, unknown legacy history and both provenance rollback guards"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
