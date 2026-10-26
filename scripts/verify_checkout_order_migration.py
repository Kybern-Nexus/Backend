"""Disposable unpaid order migration, immutable terms, lifecycle and rollback proof."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "orders_verify_" + uuid4().hex[:16]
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
    with scratch.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE indexname='ix_checkout_reviews_expiry'"
                )
            )
            == 1
        )
    command.downgrade(cfg, "c01f20261026f")
    command.upgrade(cfg, "head")
    owner, store, review, order = uuid4(), uuid4(), uuid4(), uuid4()
    with scratch.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users(id,first_name,last_name,email,is_active) VALUES(:id,'Synthetic','Order','order-migration@example.com',true)"
            ),
            {"id": owner},
        )
        conn.execute(
            text(
                "INSERT INTO stores(id,owner_id,store_name,location,address,store_status) VALUES(:id,:owner,'Synthetic order','Synthetic','Synthetic','ACTIVE')"
            ),
            {"id": store, "owner": owner},
        )
        conn.execute(
            text(
                "INSERT INTO commerce_checkout_reviews(id,buyer_id,store_id,client_id,request,snapshot,expires_at) VALUES(:id,:buyer,:store,:client,'{}','{}',NOW()+interval '15 minutes')"
            ),
            {"id": review, "buyer": owner, "store": store, "client": uuid4()},
        )
        conn.execute(
            text(
                "INSERT INTO commerce_checkout_orders(id,buyer_id,store_id,review_id,client_id,reference,snapshot,financial_terms,expires_at) VALUES(:id,:buyer,:store,:review,:client,'MP-SYNTHETIC','{}','{}',NOW()+interval '15 minutes')"
            ),
            {
                "id": order,
                "buyer": owner,
                "store": store,
                "review": review,
                "client": uuid4(),
            },
        )
    for sql in [
        "UPDATE commerce_checkout_orders SET snapshot=jsonb_build_object('tamper',true)",
        "UPDATE commerce_checkout_orders SET expires_at=expires_at+interval '1 hour'",
        "DELETE FROM commerce_checkout_reviews",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError(
                "Immutable terms and referenced review must be protected"
            )
    with scratch.begin() as conn:
        conn.execute(text("UPDATE commerce_checkout_orders SET status='cancelled'"))
    try:
        with scratch.begin() as conn:
            conn.execute(text("UPDATE commerce_checkout_orders SET status='unpaid'"))
    except DBAPIError:
        pass
    else:
        raise AssertionError("Cancelled orders cannot revive")
    try:
        command.downgrade(cfg, "c01f20261026f")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated orders must block downgrade")
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_orders")) == 1
        conn.execute(text("DELETE FROM commerce_checkout_orders"))
    command.downgrade(cfg, "c01f20261026f")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_reviews")) == 1
    print(
        "PASS: fresh/empty roundtrip, immutable terms, guarded lifecycle, referenced-review protection and populated rollback refusal"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
