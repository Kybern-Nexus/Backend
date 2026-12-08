"""Verification tests for Admin RBAC permissions and audited FinanceCase hold resolution."""

# ruff: noqa: F401, F811
import base64
import json
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.ledger import digest
from api.modules.commerce.orchestration_models import FinanceCase, FinanceCaseEvent
from api.modules.support import access
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.admin_factory import mirror_admin
from verification.test_browser_sessions import identity, work

pytestmark = pytest.mark.integration


def test_expanded_admin_permissions_allowed_in_staff_grant(identity, monkeypatch):
    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    factory, uid = identity
    perms = [
        "analytics.read",
        "finance.read",
        "finance.operate",
        "staff.read",
        "staff.manage",
        "users.read",
        "users.manage",
        "stores.read",
        "stores.manage",
        "orders.read",
        "audit.read",
    ]
    with factory.begin() as db:
        mirror_admin(db, db.get(User, uid))
        grant = access.invite(db, uid, perms, "synthetic-operator")
        assert set(grant.permissions) == set(perms)


def test_guard_finance_case_rejects_unhold_even_with_operator_annotation(identity):
    factory, uid = identity
    now = utcnow()
    store_id = uuid4()
    # Exercise the database guard inside one rolled-back transaction; the
    # polymorphic target is irrelevant to this trigger, so no release is sent.
    with factory() as db:
        owner = db.get(User, uid)
        db.add(
            Store(
                id=store_id,
                owner_id=owner.id,
                store_name="Synthetic Store",
                store_status=StoreStatus.ACTIVE,
                location="Lagos",
                address="Synthetic test address",
            )
        )
        db.flush()
        case = FinanceCase(
            id=uuid4(),
            target_kind="release",
            target_id=uuid4(),
            store_id=store_id,
            provider="synthetic",
            reason="lookup_budget_exhausted",
            state="open",
            financial_hold=True,
            revision=0,
            created_at=now,
        )
        db.add(case)
        db.flush()
        case_id = case.id

        with (
            pytest.raises(DBAPIError, match="Invalid case mutation"),
            db.begin_nested(),
        ):
            case.financial_hold = False
            case.revision += 1
            db.flush()

        row = db.get(FinanceCase, case_id)
        db.add(
            FinanceCaseEvent(
                case_id=row.id,
                client_id=uuid4(),
                actor_id=uid,
                action="resolve",
                reason_code="admin_resolved",
                fingerprint=digest({"case_id": str(row.id), "action": "resolve"}),
                occurred_at=now,
            )
        )
        db.flush()
        with (
            pytest.raises(DBAPIError, match="Invalid case mutation"),
            db.begin_nested(),
        ):
            row.state = "resolved"
            row.financial_hold = False
            row.revision += 1
            db.flush()
        db.expire(row)
        refreshed = db.get(FinanceCase, case_id)
        assert refreshed.financial_hold is True
        assert refreshed.state == "open"


def test_deployed_staff_clear_branch_upgrades_to_one_evidence_gated_head():
    """Exercise the owner's exact new branch without mutating shared test tables."""
    import subprocess
    import sys
    from sqlalchemy import text
    from api.v1.database.db import engine
    from verification.migration_isolation import migration_database, parent_relations
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    expected_heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
    assert len(expected_heads) == 1
    with engine.connect() as db:
        original_relations = parent_relations(db)
    with migration_database(engine) as (destination, env):
        for target in ["a04b20261208", "head"]:
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", target],
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert result.returncode == 0, result.stderr[-2000:]
        with destination.connect() as db:
            assert (
                db.execute(text("SELECT version_num FROM alembic_version"))
                .scalars()
                .all()
                == expected_heads
            )
            definition = db.scalar(
                text(
                    "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.proname='guard_finance_case'"
                )
            )
            assert "commerce_release_reconciliations" in definition
            assert "staff_actor_id" not in definition
    with engine.connect() as db:
        assert parent_relations(db) == original_relations
