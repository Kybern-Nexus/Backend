"""Disposable immutable-financial-review migration and parent-cleanup proof."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "terms_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from api.v1.database import registry  # noqa: F401
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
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
    command.downgrade(cfg, "c01d20261026d")
    command.upgrade(cfg, "head")
    user, store, review = uuid4(), uuid4(), uuid4()
    with Session(scratch) as db, db.begin():
        db.add(
            User(
                id=user,
                first_name="Synthetic",
                last_name="Terms migration",
                email="terms-migration@example.com",
            )
        )
        db.flush()
        db.add(
            Store(
                id=store,
                owner_id=user,
                store_name="Synthetic financial terms",
                location="Synthetic",
                address="Synthetic",
            )
        )
    with scratch.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO commerce_checkout_reviews(id,buyer_id,store_id,client_id,request,snapshot,expires_at) VALUES(:id,:buyer,:store,:client,'{}','{}',NOW()+interval '15 minutes')"
            ),
            {"id": review, "buyer": user, "store": store, "client": uuid4()},
        )
        conn.execute(
            text(
                "INSERT INTO commerce_checkout_financial_terms(review_id,policy,review_digest,terms) VALUES (:id,'synthetic-v1',:digest,'{}')"
            ),
            {"id": review, "digest": "0" * 64},
        )
    for statement in [
        "UPDATE commerce_checkout_financial_terms SET terms='{}'",
        "DELETE FROM commerce_checkout_financial_terms",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(statement))
        except DBAPIError:
            pass
        else:
            raise AssertionError("Financial review records must be immutable")
    try:
        command.downgrade(cfg, "c01d20261026d")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Financial provenance must block downgrade")
    with scratch.begin() as conn:
        assert (
            conn.scalar(text("SELECT count(*) FROM commerce_checkout_financial_terms"))
            == 1
        )
        conn.execute(text("DELETE FROM commerce_checkout_reviews"))
        assert (
            conn.scalar(text("SELECT count(*) FROM commerce_checkout_financial_terms"))
            == 0
        )
    command.downgrade(cfg, "c01d20261026d")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM stores")) == 1
    print(
        "PASS: fresh/empty roundtrip, immutable update/delete, populated rollback guard and parent cascade"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
