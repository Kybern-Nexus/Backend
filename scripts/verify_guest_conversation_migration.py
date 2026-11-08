"""Disposable database: participant backfill, migration replay and loss guard."""

import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "r01_guest_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from api.v1.utils.config import settings


def main():
    url = make_url(settings.DATABASE_URL)
    assert url.host in {"127.0.0.1", "localhost", "::1"} and url.database == name
    admin = create_engine(
        url.set(database="backend_verify"), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as db:
        db.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = None
    try:
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(cfg, "e05e20261107e")
        scratch = create_engine(url)
        ident = uuid4()
        with scratch.begin() as db:
            db.execute(
                text(
                    "INSERT INTO users(id,first_name,last_name,email,role,email_verified,auth_provider,is_active) VALUES(:id,'Synthetic','Migration',:email,'BUYER',true,'EMAIL_PASSWORD',true)"
                ),
                {"id": ident, "email": str(ident) + "@example.com"},
            )
        command.upgrade(cfg, "head")
        with scratch.begin() as db:
            assert (
                db.scalar(
                    text("SELECT user_id FROM conversation_participants WHERE id=:id"),
                    {"id": ident},
                )
                == ident
            )
            assert "conversation_guest_claims" in inspect(db).get_table_names()
            for table, column in [
                ("store_conversations", "buyer_id"),
                ("store_conversation_messages", "author_id"),
                ("store_context_facts", "confirmed_by"),
                ("store_seller_reviews", "buyer_id"),
                ("negotiation_offers", "issuer_id"),
            ]:
                assert any(
                    f["constrained_columns"] == [column]
                    and f["referred_table"] == "conversation_participants"
                    for f in inspect(db).get_foreign_keys(table)
                )
        command.downgrade(cfg, "e05e20261107e")
        command.upgrade(cfg, "head")
        guest = uuid4()
        with scratch.begin() as db:
            db.execute(
                text(
                    "INSERT INTO anonymous_sessions(id,token_hash,expires_at) VALUES(:id,:hash,now()+interval '1 day')"
                ),
                {"id": guest, "hash": uuid4().hex + uuid4().hex},
            )
            db.execute(
                text(
                    "INSERT INTO conversation_participants(id,guest_id) VALUES(:id,:id)"
                ),
                {"id": guest},
            )
        try:
            command.downgrade(cfg, "e05e20261107e")
        except DBAPIError as exc:
            assert "Guest history requires retained participant schema" in str(exc.orig)
        else:
            raise AssertionError("Downgrade discarded guest identity")
        with scratch.begin() as db:
            assert (
                db.scalar(
                    text("SELECT count(*) FROM conversation_participants WHERE id=:id"),
                    {"id": guest},
                )
                == 1
            )
            db.execute(
                text("DELETE FROM anonymous_sessions WHERE id=:id"), {"id": guest}
            )
        command.downgrade(cfg, "e05e20261107e")
        command.upgrade(cfg, "head")
        print(
            "PASS: existing-user backfill, five participant foreign keys, migration replay and populated-guest downgrade refusal."
        )
    finally:
        if scratch:
            scratch.dispose()
        with admin.connect() as db:
            db.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


if __name__ == "__main__":
    main()
