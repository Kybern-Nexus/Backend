"""Verification tests for Admin RBAC permissions and audited FinanceCase hold resolution."""

# ruff: noqa: F401, F811
import base64
import json
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.finance_cases import open_case
from api.modules.commerce.ledger import digest
from api.modules.commerce.orchestration_models import FinanceCaseEvent
from api.modules.support import access
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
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
        grant = access.invite(db, uid, perms, "synthetic-operator")
        assert set(grant.permissions) == set(perms)


def test_guard_finance_case_blocks_direct_unhold_and_allows_audited_resolve(identity):
    factory, uid = identity
    now = utcnow()
    store_id = uuid4()
    with factory.begin() as db:
        owner = db.get(User, uid)
        db.add(
            Store(
                id=store_id,
                owner_id=owner.id,
                store_name="Synthetic Store",
                store_status=StoreStatus.ACTIVE,
                location="Lagos",
            )
        )
        db.flush()
        case = open_case(
            db,
            "release",
            uuid4(),
            "lookup_budget_exhausted",
            financial_hold=True,
            now=now,
        )
        case_id = case.id

    with pytest.raises(DBAPIError, match="Invalid case mutation"):
        with factory.begin() as db:
            row = db.get(type(case), case_id)
            row.financial_hold = False
            row.revision += 1

    with factory.begin() as db:
        row = db.get(type(case), case_id)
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
        row.state = "resolved"
        row.financial_hold = False
        row.revision += 1

    with factory() as db:
        refreshed = db.get(type(case), case_id)
        assert refreshed.state == "resolved"
        assert refreshed.financial_hold is False
