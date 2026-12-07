"""Actual staff moderation/reconciliation runbooks retain scope and financial holds."""

# ruff: noqa: F401,F811
import base64
import json
from contextlib import contextmanager
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import delete, select

from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.infrastructure.jobs.models import utcnow
from api.modules.admin.auth import admin_cookie_name
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.commerce import finance_cases
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.orchestration_models import FinanceCase
from api.modules.engagement import moderation, reviews
from api.modules.engagement.review_models import ReviewReport
from api.modules.support import access
from api.modules.support import work as support
from api.modules.support.http import ModerationCommand
from api.modules.support.models import StaffGrant, StaffWork
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.admin_factory import mirror_admin, native_session
from verification.test_durable_jobs import work
from verification.test_payouts import (
    available_scope,
    balances,
    buyer_cart,
    catalog,
    chat,
    eligible_scope,
    funded,
    identity,
    payout_scope,
    prepared,
    reserve,
    scenario,
)
from verification.test_payouts import (
    work as work_fixture,
)
from verification.test_receipt_confirmation import received
from verification.test_support_access import enroll

pytestmark = pytest.mark.integration


@contextmanager
def agent(factory, monkeypatch):
    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    uid = uuid4()
    with factory.begin() as db:
        db.add(
            User(
                id=uid,
                email=f"{uid}@example.test",
                first_name="Synthetic",
                last_name="Staff",
                role=RoleType.BUYER,
                email_verified=True,
                is_active=True,
            )
        )
        db.flush()
        mirror_admin(db, db.get(User, uid))
        access.invite(db, uid, sorted(access.PERMISSIONS), "synthetic-operator")
        pair = native_session(db, db.get(User, uid), settings)
    enroll((factory, uid, pair.session_id), utcnow())
    try:
        yield uid, pair
    finally:
        with factory.begin() as db:
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id == pair.session_id
                )
            )
            db.execute(delete(AdminSession).where(AdminSession.id == pair.session_id))
            from api.modules.commerce.orchestration_models import FinanceCaseEvent

            if db.scalar(
                select(FinanceCaseEvent.id)
                .where(
                    (FinanceCaseEvent.actor_id == uid)
                    | (FinanceCaseEvent.staff_actor_id == uid)
                )
                .limit(1)
            ):
                access.revoke(db, uid, "synthetic-cleanup")
                db.get(User, uid).is_active = False
            else:
                db.execute(delete(AdminUser).where(AdminUser.id == uid))
                db.execute(delete(User).where(User.id == uid))


def test_assigned_moderation_preserves_original_and_is_reversible(
    received, monkeypatch
):
    factory = received.ctx[0]
    with factory.begin() as db:
        review = reviews.create(
            db,
            db.get(User, received.ctx[2]),
            received.ident,
            "product",
            UUID(db.get(LedgerItem, received.item_id).terms["selection"]["product_id"]),
            reviews.Feedback(
                rating=1,
                body="The order experience was disappointing and support was slow.",
            ),
        )
        rid = review.id
        reviews.report(db, db.get(User, received.ctx[1]), rid, "abuse")
        support.sync(db)
        wid = db.scalar(select(StaffWork.id).where(StaffWork.review_id == rid))
        reference = db.get(StaffWork, wid).reference
        for conflict_id in [received.ctx[1], received.ctx[2]]:
            mirror_admin(db, db.get(User, conflict_id))
            access.invite(
                db, conflict_id, ["reviews.moderate"], "synthetic-conflict-test"
            )
            with pytest.raises(HTTPException):
                support.assign(db, reference, conflict_id, "synthetic-conflict-test")
    with agent(factory, monkeypatch) as (uid, pair):
        with factory.begin() as db:
            user = db.get(AdminUser, uid)
            session = db.get(AdminSession, pair.session_id)
            with pytest.raises(HTTPException):
                support.read(db, user, session, wid)
            support.assign(db, reference, uid, "synthetic-assignment")
            view = support.read(db, user, session, wid)
            assert view["rating"] == 1 and db.scalar(
                select(moderation.visible_expression(rid))
            )
            support.moderate(
                db,
                user,
                session,
                wid,
                ModerationCommand(
                    command_id=uuid4(),
                    expected_version=view["version"],
                    action="no_action",
                    reason="no_violation",
                ),
            )
            assert db.scalar(select(moderation.visible_expression(rid)))
            view = support.read(db, user, session, wid)
            cmd = ModerationCommand(
                command_id=uuid4(),
                expected_version=view["version"],
                action="hide",
                reason="abuse",
            )
            assert support.moderate(db, user, session, wid, cmd)["recorded"]
            assert support.moderate(db, user, session, wid, cmd)["recorded"]
            assert not db.scalar(select(moderation.visible_expression(rid)))
            fresh = support.read(db, user, session, wid)
            assert fresh["body"] == view["body"] and fresh["version"] != view["version"]
            support.moderate(
                db,
                user,
                session,
                wid,
                ModerationCommand(
                    command_id=uuid4(),
                    expected_version=fresh["version"],
                    action="restore",
                    reason="abuse",
                ),
            )
            assert db.scalar(select(moderation.visible_expression(rid)))
            with pytest.raises(HTTPException):
                support.moderate(
                    db,
                    user,
                    session,
                    wid,
                    ModerationCommand(
                        command_id=uuid4(),
                        expected_version=view["version"],
                        action="hide",
                        reason="spam",
                    ),
                )
            db.get(StaffGrant, uid).permissions = ["finance.reconcile"]
            with pytest.raises(HTTPException):
                support.read(db, user, session, wid)


def test_assigned_finance_review_cannot_move_money_or_clear_hold(
    eligible_scope, monkeypatch
):
    scope = eligible_scope
    factory = scope.ctx[0]
    request = reserve(scope)
    before = balances(scope)
    with factory.begin() as db:
        case = finance_cases.open_case(
            db, "payout", UUID(request["id"]), "synthetic_case", financial_hold=True
        )
        cid = case.id
        support.sync(db)
        wid = db.scalar(select(StaffWork.id).where(StaffWork.finance_id == cid))
        ref = db.get(StaffWork, wid).reference
        for conflict_id in [scope.ctx[1], scope.ctx[2]]:
            mirror_admin(db, db.get(User, conflict_id))
            access.invite(
                db, conflict_id, ["finance.reconcile"], "synthetic-conflict-test"
            )
            with pytest.raises(HTTPException):
                support.assign(db, ref, conflict_id, "synthetic-conflict-test")
    try:
        with agent(factory, monkeypatch) as (uid, pair):
            try:
                with factory.begin() as db:
                    support.assign(db, ref, uid, "synthetic-assignment")
                    user = db.get(AdminUser, uid)
                    session = db.get(AdminSession, pair.session_id)
                    view = support.read(db, user, session, wid)
                    command = finance_cases.Decision(
                        client_id=uuid4(),
                        expected_revision=view["revision"],
                        action="keep_held",
                    )
                    result = support.reconcile(db, user, session, wid, command)
                    assert result["financial_hold"] and not result["money_moved"]
                    assert support.reconcile(db, user, session, wid, command) == result
                    assert balances(scope) == before
                    with pytest.raises(HTTPException):
                        support.reconcile(
                            db,
                            user,
                            session,
                            wid,
                            finance_cases.Decision(
                                client_id=uuid4(),
                                expected_revision=view["revision"],
                                action="acknowledge",
                            ),
                        )
                    with pytest.raises(HTTPException):
                        support.reconcile(
                            db,
                            user,
                            session,
                            wid,
                            finance_cases.Decision(
                                client_id=uuid4(),
                                expected_revision=view["revision"] + 1,
                                action="record_evidence",
                                evidence_id=uuid4(),
                            ),
                        )
                    support.assign(db, ref, uid, "synthetic-unassign", remove=True)
                    with pytest.raises(HTTPException):
                        support.read(db, user, session, wid)
            finally:
                pass  # Financial audit is removed only with its fixture store parent.
    finally:
        pass
