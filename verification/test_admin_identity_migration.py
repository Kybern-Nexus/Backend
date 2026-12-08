"""A populated legacy staff grant/elevation survives the admin identity split."""

import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import text

from api.v1.database import registry  # noqa: F401 - register legacy relationships
from api.v1.database.db import engine

from verification.migration_isolation import migration_database, parent_relations

pytestmark = pytest.mark.integration


def test_legacy_staff_upgrade_preserves_audit_and_retires_browser_authority():
    assert engine.url.database == "backend_verify"
    uid, sid = uuid4(), uuid4()

    def upgrade(revision):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", revision],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stderr[-5000:]

    with engine.connect() as db:
        original_relations = parent_relations(db)
    with migration_database(engine) as (destination, env):
        upgrade("a01m20261207")
        with destination.begin() as db:
            db.execute(
                text(
                    "INSERT INTO users(id,first_name,last_name,email,role,is_active,email_verified) VALUES (:id,'Synthetic','Staff',:email,'BUYER',true,true)"
                ),
                {"id": uid, "email": f"{uid}@example.test"},
            )
            db.execute(
                text(
                    "INSERT INTO support_staff_grants(user_id,state,permissions,version,last_counter,failures,created_at,secret_ciphertext) VALUES (:id,'active','[\"cases.read\"]',1,-1,0,now(),'synthetic-encrypted-seed')"
                ),
                {"id": uid},
            )
            db.execute(
                text(
                    "INSERT INTO browser_sessions(id,user_id,csrf_nonce,authenticated_at,created_at,expires_at,idle_expires_at,version,strength) VALUES (:sid,:uid,:sid,now(),now(),now()+interval '1 day',now()+interval '1 hour',1,'password')"
                ),
                {"sid": sid, "uid": uid},
            )
            db.execute(
                text(
                    "INSERT INTO support_staff_elevations(session_id,user_id,grant_version,verified_at,expires_at) VALUES (:sid,:uid,1,now(),now()+interval '10 minutes')"
                ),
                {"sid": sid, "uid": uid},
            )
        upgrade("head")
        upgrade("head")
        with destination.begin() as db:
            assert (
                db.scalar(
                    text("SELECT marketplace_user_id FROM admin_users WHERE id=:id"),
                    {"id": uid},
                )
                == uid
            )
            assert db.scalar(
                text("SELECT revoked_at IS NOT NULL FROM admin_sessions WHERE id=:id"),
                {"id": sid},
            )
            assert (
                db.scalar(
                    text(
                        "SELECT user_id FROM support_staff_elevations WHERE session_id=:id"
                    ),
                    {"id": sid},
                )
                == uid
            )
            assert db.scalar(text("SELECT count(*) FROM admin_users")) == 1
    with engine.connect() as db:
        assert parent_relations(db) == original_relations
