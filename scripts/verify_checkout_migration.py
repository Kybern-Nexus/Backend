"""Disposable checkout migration roundtrip; populated snapshots block rollback."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from uuid import uuid4
from datetime import timedelta
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "checkout_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from api.v1.database import registry  # noqa: F401
from api.modules.commerce.models import CheckoutReview, FulfilmentSettings
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.infrastructure.jobs.models import utcnow

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "e01c20261025c")
    with Session(scratch) as db, db.begin():
        user = User(
            first_name="Synthetic",
            last_name="Migration",
            email="checkout-migration@example.invalid",
        )
        db.add(user)
        db.flush()
        store = Store(
            owner_id=user.id,
            store_name="Synthetic migration",
            location="Synthetic",
            address="Synthetic",
        )
        db.add(store)
        db.flush()
        db.add(
            FulfilmentSettings(
                store_id=store.id, revision=1, config={"synthetic": True}
            )
        )
        db.add(
            CheckoutReview(
                buyer_id=user.id,
                store_id=store.id,
                client_id=uuid4(),
                request={},
                snapshot={},
                expires_at=utcnow() + timedelta(minutes=15),
            )
        )
    try:
        command.downgrade(cfg, "c01b598fec30d")
    except DBAPIError:
        pass
    else:
        raise AssertionError(
            "Populated fulfilment settings must block destructive downgrade"
        )
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM store_fulfilment_settings")) == 1
        conn.execute(text("DELETE FROM store_fulfilment_settings"))
    command.downgrade(cfg, "c01b598fec30d")
    with scratch.connect() as conn:
        assert "store_fulfilment_settings" not in inspect(conn).get_table_names()
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_reviews")) == 1
    command.upgrade(cfg, "e01c20261025c")
    try:
        command.downgrade(cfg, "c01a487edb29c")
    except DBAPIError:
        pass
    else:
        raise AssertionError(
            "Populated checkout reviews must block destructive downgrade"
        )
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_reviews")) == 1
        assert (
            conn.scalar(text("SELECT version_num FROM alembic_version"))
            == "e01c20261025c"
        )
        conn.execute(text("DELETE FROM commerce_checkout_reviews"))
    command.downgrade(cfg, "c01a487edb29c")
    with scratch.connect() as conn:
        assert "commerce_checkout_reviews" not in inspect(conn).get_table_names()
    command.upgrade(cfg, "e01c20261025c")
    print(
        "PASS: fresh -> head; populated fulfilment settings and checkout reviews block rollback without data loss; empty rollback/re-upgrade preserves parent reviews"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
