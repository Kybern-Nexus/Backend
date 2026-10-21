import os
from uuid import uuid4
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "p03_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from alembic.config import Config
from alembic import command

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    scratch = create_engine(url)
    with scratch.connect() as conn:
        assert any(
            i["name"] == "ix_catalog_product_comparison"
            for i in inspect(conn).get_indexes("catalog_products")
        )
        assert any(
            i["name"] == "ix_pricepal_history"
            for i in inspect(conn).get_indexes("pricepal_decisions")
        )
        assert {"negotiation_offers", "negotiation_agreements"} <= set(
            inspect(conn).get_table_names()
        )
    scratch.dispose()
    command.downgrade(cfg, "p01f812bc901a")
    command.upgrade(cfg, "head")
    print(
        "PASS: disposable empty -> head -> p01f812bc901a -> head; both context indexes and offer/agreement tables verified"
    )
finally:
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
