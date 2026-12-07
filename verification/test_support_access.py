"""Real staff invitation, encrypted MFA, revocation and session authority fencing."""

# ruff: noqa: F401,F811
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession
from api.infrastructure.jobs.models import utcnow
from api.modules.admin.auth import admin_cookie_name
from api.modules.admin.auth import router as native_router
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.support import access
from api.modules.support.models import StaffAudit, StaffGrant
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.admin_factory import mirror_admin, native_session
from verification.test_browser_sessions import identity, work

pytestmark = pytest.mark.integration


@pytest.fixture
def staff(identity, monkeypatch):
    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    factory, uid = identity
    with factory.begin() as db:
        pair = native_session(db, db.get(User, uid), settings)
        mirror_admin(db, db.get(User, uid))
        access.invite(db, uid, ["cases.read"], "synthetic-operator")
    return factory, uid, pair.session_id


def enroll(staff, now):
    factory, uid, sid = staff
    with factory.begin() as db:
        secret = access.begin_enrollment(
            db, db.get(AdminUser, uid), db.get(AdminSession, sid), now=now
        )
    with factory.begin() as db:
        assert access.verify(
            db,
            db.get(User, uid),
            db.get(AdminSession, sid),
            access.totp(secret, int(now.timestamp()) // 30),
            now=now,
        )
    return secret


def test_rfc6238_sha1_six_digit_vector():
    assert (
        access.totp(base64.b32encode(b"12345678901234567890").decode(), 59 // 30)
        == "287082"
    )


def test_invitation_alone_is_not_privileged_and_secrets_are_encrypted(staff):
    factory, uid, sid = staff
    now = utcnow()
    with factory.begin() as db, pytest.raises(HTTPException):
        access.require(
            db, db.get(AdminUser, uid), db.get(AdminSession, sid), "cases.read", now=now
        )
    secret = enroll(staff, now)
    with factory.begin() as db:
        user = db.get(AdminUser, uid)
        session = db.get(AdminSession, sid)
        assert (
            access.require(db, user, session, "cases.read", now=now).state == "active"
        )
        row = db.get(StaffGrant, uid)
        assert secret not in row.secret_ciphertext and row.pending_ciphertext is None
        assert secret not in str(
            list(db.scalars(select(StaffAudit.facts).where(StaffAudit.user_id == uid)))
        )
        with pytest.raises(HTTPException):
            access.require(db, user, session, "finance.reconcile", now=now)


def test_elevation_does_not_cross_sessions_or_survive_expiry_or_revocation(staff):
    factory, uid, sid = staff
    now = utcnow()
    enroll(staff, now)
    with factory.begin() as db:
        user = db.get(AdminUser, uid)
        other = native_session(db, user, settings)
        with pytest.raises(HTTPException):
            access.require(
                db,
                user,
                db.get(AdminSession, other.session_id),
                "cases.read",
                now=now,
            )
        with pytest.raises(HTTPException):
            access.require(
                db,
                user,
                db.get(AdminSession, sid),
                "cases.read",
                now=now + timedelta(seconds=settings.SUPPORT_MFA_TTL_SECONDS),
            )
        access.revoke(db, uid, "synthetic-operator")
    with factory() as db, pytest.raises(HTTPException):
        access.require(
            db, db.get(AdminUser, uid), db.get(AdminSession, sid), "cases.read", now=now
        )


def test_replayed_code_fails_and_bad_attempt_lock_is_persisted(staff):
    factory, uid, sid = staff
    now = utcnow()
    secret = enroll(staff, now)
    with factory.begin() as db:
        user = db.get(AdminUser, uid)
        session = db.get(AdminSession, sid)
        assert not access.verify(
            db, user, session, access.totp(secret, int(now.timestamp()) // 30), now=now
        )
        for _ in range(4):
            assert not access.verify(db, user, session, "not-a-code", now=now)
    with factory.begin() as db, pytest.raises(HTTPException) as exc:
        access.verify(
            db, db.get(AdminUser, uid), db.get(AdminSession, sid), "not-a-code", now=now
        )
    assert exc.value.status_code == 429


def test_one_time_code_cannot_elevate_two_sessions_concurrently(staff):
    factory, uid, sid = staff
    now = utcnow()
    secret = enroll(staff, now)
    with factory.begin() as db:
        other = native_session(db, db.get(User, uid), settings)
    later = now + timedelta(seconds=30)
    code = access.totp(secret, int(later.timestamp()) // 30)

    def attempt(session_id):
        with factory.begin() as db:
            return access.verify(
                db,
                db.get(User, uid),
                db.get(AdminSession, session_id),
                code,
                now=later,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, [sid, other.session_id])) == [False, True]


def test_staff_audit_cannot_be_rewritten(staff):
    factory, uid, _ = staff
    with factory.begin() as db, pytest.raises(DBAPIError):
        db.execute(
            update(StaffAudit).where(StaffAudit.user_id == uid).values(event="forged")
        )


def test_actual_http_enrollment_requires_cookie_and_csrf_and_persists_lockout(staff):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity.http import router as identity_router
    from api.modules.support.http import router
    from api.v1.database.db import get_db

    factory, uid, _ = staff
    app = FastAPI()
    app.include_router(identity_router)
    app.include_router(native_router)
    app.include_router(router)

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    with factory.begin() as db:
        pair = native_session(db, db.get(User, uid), settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/support/access").status_code == 401
        client.cookies.set(admin_cookie_name(), pair.access)
        assert client.get("/api/v1/support/access").json()["mfa_verified"] is False
        assert client.post("/api/v1/support/mfa/enroll").status_code == 403
        csrf = client.get("/api/v1/admin/auth/csrf").json()["csrf_token"]
        headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": csrf}
        response = client.post("/api/v1/support/mfa/enroll", headers=headers)
        assert (
            response.status_code == 200
            and "no-store" in response.headers["cache-control"]
        )
        secret = response.json()["secret"]
        code = access.totp(secret, int(utcnow().timestamp()) // 30)
        assert (
            client.post(
                "/api/v1/support/mfa/verify", json={"code": code}, headers=headers
            ).status_code
            == 200
        )
        assert client.get("/api/v1/support/access").json()["mfa_verified"] is True
        assert (
            client.post(
                "/api/v1/support/mfa/verify",
                json={"code": "123456", "staff": True},
                headers=headers,
            ).status_code
            == 422
        )
        # Replaying the accepted code is always invalid, including when its digits
        # happen to equal a synthetic "wrong" value.
        for _ in range(5):
            assert (
                client.post(
                    "/api/v1/support/mfa/verify", json={"code": code}, headers=headers
                ).status_code
                == 403
            )
        assert (
            client.post(
                "/api/v1/support/mfa/verify", json={"code": code}, headers=headers
            ).status_code
            == 429
        )
    with factory() as db:
        assert db.get(StaffGrant, uid).failures == 5


def test_logout_immediately_invalidates_existing_staff_elevation(staff):
    factory, uid, sid = staff
    now = utcnow()
    enroll(staff, now)
    with factory.begin() as db:
        db.get(AdminSession, sid).revoked_at = now
    with factory() as db, pytest.raises(HTTPException):
        access.require(
            db, db.get(AdminUser, uid), db.get(AdminSession, sid), "cases.read", now=now
        )


from uuid import UUID, uuid4

from api.modules.commerce import human_decisions
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.support import cases
from verification.test_human_dispute_reviews import human_scope
from verification.test_item_disputes import (
    buyer_cart,
    catalog,
    chat,
    funded_fixture,
    paid_dispute_scope,
    prepared,
    scenario,
)


def test_assigned_mfa_staff_can_decide_but_revoked_assignment_cannot_read(
    human_scope, monkeypatch
):
    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    funded, case, staff_id, _ = human_scope
    factory = funded[0][0]
    case_id = UUID(case["id"])
    from sqlalchemy import delete

    from api.infrastructure.identity.models import RefreshCredential

    with factory.begin() as db:
        mirror_admin(db, db.get(User, staff_id))
        access.invite(
            db,
            staff_id,
            ["cases.read", "cases.decide", "cases.review"],
            "synthetic-operator",
        )
        pair = native_session(db, db.get(User, staff_id), settings)
    try:
        enroll((factory, staff_id, pair.session_id), utcnow())
        with factory.begin() as db:
            user = db.get(User, staff_id)
            session = db.get(AdminSession, pair.session_id)
            with pytest.raises(HTTPException):
                cases.read(db, user, session, case_id)
            assert cases.listing(db, user, session)["total"] == 0
            access.assign(db, staff_id, case_id, "synthetic-operator")
            assert (
                cases.listing(db, user, session)["items"][0]["reference"]
                == case["reference"]
            )
            projected = cases.read(db, user, session, case_id)
            assert projected["items"][0]["product_name"]
            row = db.get(DisputeCase, case_id)
            decision = human_decisions.decide(
                db,
                user,
                case_id,
                human_decisions.Decision(
                    client_id=uuid4(),
                    expected_version=human_decisions.version(db, row),
                    outcomes={funded[4]: "keep_without_refund"},
                    reason="Synthetic evidence reviewed; the received goods match the agreed selection.",
                ),
                authority=cases.Authority(session.id),
                now=case["opened_at"] + timedelta(seconds=2),
            )
            assert (
                decision["funds_held"]
                and not decision["funds_released"]
                and not decision["refund_completed"]
            )
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.modules.support.http import router
        from api.v1.database.db import get_db

        app = FastAPI()
        app.include_router(router)

        def database():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = database
        with TestClient(app) as client:
            client.cookies.set(admin_cookie_name(), pair.access)
            response = client.get(f"/api/v1/support/cases/{case_id}")
            assert (
                response.status_code == 200
                and response.json()["reference"] == case["reference"]
            )
            assert "no-store" in response.headers["cache-control"]
            assert client.get("/api/v1/support/cases").json()["total"] == 1
            assert (
                client.get(
                    f"/api/v1/support/cases/{case_id}/evidence/{uuid4()}"
                ).status_code
                == 404
            )
            with factory.begin() as db:
                access.unassign(db, staff_id, case_id, "synthetic-operator")
            assert client.get(f"/api/v1/support/cases/{case_id}").status_code == 403
            assert client.get("/api/v1/support/cases").json()["total"] == 0
        owner_id = funded[0][1]
        with factory.begin() as db:
            mirror_admin(db, db.get(User, owner_id))
            access.invite(
                db, owner_id, ["cases.read", "cases.decide"], "synthetic-operator"
            )
            owner_pair = native_session(db, db.get(User, owner_id), settings)
        enroll((factory, owner_id, owner_pair.session_id), utcnow())
        with factory.begin() as db:
            with pytest.raises(HTTPException):
                access.assign(db, owner_id, case_id, "synthetic-operator")
            with pytest.raises(HTTPException):
                cases.Authority(owner_pair.session_id).authorize(
                    db, db.get(User, owner_id), db.get(DisputeCase, case_id), "decide"
                )
    finally:
        with factory.begin() as db:
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id == pair.session_id
                )
            )
            db.execute(delete(AdminSession).where(AdminSession.id == pair.session_id))


def test_mfa_reset_requires_fresh_enrollment_and_invalidates_elevation(staff):
    factory, uid, sid = staff
    now = utcnow()
    enroll(staff, now)
    with factory.begin() as db:
        access.reset_mfa(db, uid, "synthetic-recovery-ticket")
        with pytest.raises(HTTPException):
            access.require(
                db,
                db.get(User, uid),
                db.get(AdminSession, sid),
                "cases.read",
                now=now,
            )
        assert db.get(StaffGrant, uid).state == "invited"


def test_staff_http_decision_stale_retry_and_permission_fences(
    human_scope, monkeypatch
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import delete

    from api.infrastructure.identity.http import router as identity_router
    from api.infrastructure.identity.models import RefreshCredential
    from api.modules.commerce.ledger import item_balances
    from api.modules.support.http import router
    from api.v1.database.db import get_db

    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    funded, case, uid, _ = human_scope
    factory = funded[0][0]
    cid = UUID(case["id"])
    decision_now = case["opened_at"] + timedelta(seconds=3)
    monkeypatch.setattr(human_decisions, "utcnow", lambda: decision_now)
    with factory.begin() as db:
        mirror_admin(db, db.get(User, uid))
        access.invite(
            db,
            uid,
            ["cases.read", "cases.decide", "cases.review"],
            "synthetic-operator",
        )
        access.assign(db, uid, cid, "synthetic-operator")
        pair = native_session(db, db.get(User, uid), settings)
        before = item_balances(db, funded[4])
    try:
        enroll((factory, uid, pair.session_id), utcnow())
        app = FastAPI()
        app.include_router(identity_router)
        app.include_router(native_router)
        app.include_router(router)

        def database():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = database
        with TestClient(app) as client:
            client.cookies.set(admin_cookie_name(), pair.access)
            snapshot = client.get(f"/api/v1/support/cases/{cid}").json()
            body = {
                "client_id": str(uuid4()),
                "expected_version": snapshot["case_version"],
                "outcomes": {str(funded[4]): "keep_without_refund"},
                "reason": "Synthetic adjudicator reviewed all affected quantities and current evidence.",
            }
            url = f"/api/v1/support/cases/{cid}/decisions"
            assert client.post(url, json=body).status_code == 403
            csrf = client.get("/api/v1/admin/auth/csrf").json()["csrf_token"]
            headers = {"Origin": settings.CORS_ORIGINS[0], "X-CSRF-Token": csrf}
            assert (
                client.post(
                    url, json={**body, "staff": True}, headers=headers
                ).status_code
                == 422
            )
            assert (
                client.post(
                    url,
                    json={**body, "expected_version": str(uuid4())},
                    headers=headers,
                ).status_code
                == 409
            )
            response = client.post(url, json=body, headers=headers)
            assert (
                response.status_code == 201
                and "no-store" in response.headers["cache-control"]
            )
            first = response.json()
            assert (
                client.post(url, json=body, headers=headers).json()["id"] == first["id"]
            )
            assert (
                client.post(
                    url,
                    json={
                        **body,
                        "reason": "A different command cannot reuse the original command identity.",
                    },
                    headers=headers,
                ).status_code
                == 409
            )
            updated = client.get(f"/api/v1/support/cases/{cid}").json()
            assert updated["case_version"] != snapshot["case_version"]
            with factory.begin() as db:
                assert item_balances(db, funded[4]) == before
                db.get(StaffGrant, uid).permissions = ["cases.read"]
            assert client.post(url, json=body, headers=headers).status_code == 403
    finally:
        with factory.begin() as db:
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id == pair.session_id
                )
            )
            db.execute(delete(AdminSession).where(AdminSession.id == pair.session_id))


def test_operator_runbook_cli_assignment_recovery_and_revocation(
    human_scope, monkeypatch
):
    import subprocess
    import sys

    from sqlalchemy import delete

    from api.infrastructure.identity.models import RefreshCredential

    monkeypatch.setattr(
        settings,
        "SUPPORT_MFA_ENCRYPTION_KEYS",
        SecretStr(json.dumps({"v1": base64.b64encode(b"s" * 32).decode()})),
    )
    funded, case, uid, _ = human_scope
    factory = funded[0][0]
    with factory.begin() as db:
        mirror_admin(db, db.get(User, uid))
        email = db.get(User, uid).email

    def command(action, *extra):
        return subprocess.check_output(
            [
                sys.executable,
                "-B",
                "scripts/support_staff.py",
                action,
                "--email",
                email,
                "--operator-ref",
                "synthetic-runbook-owner",
                *extra,
            ],
            text=True,
        )

    command("invite", "--permission", "cases.read")
    command("assign", "--case-reference", case["reference"])
    with factory.begin() as db:
        pair = native_session(db, db.get(User, uid), settings)
    try:
        enroll((factory, uid, pair.session_id), utcnow())
        with factory.begin() as db:
            assert (
                cases.listing(
                    db, db.get(AdminUser, uid), db.get(AdminSession, pair.session_id)
                )["total"]
                == 1
            )
        command("unassign", "--case-reference", case["reference"])
        command(
            "permissions", "--permission", "cases.read", "--permission", "cases.review"
        )
        with factory() as db, pytest.raises(HTTPException):
            access.require(
                db,
                db.get(User, uid),
                db.get(AdminSession, pair.session_id),
                "cases.read",
            )
        command("reset-mfa")
        command("revoke")
        with factory() as db:
            assert db.get(StaffGrant, uid).state == "revoked"
        command("reinvite", "--permission", "cases.read")
        with factory() as db:
            assert db.get(StaffGrant, uid).state == "invited"
        history = json.loads(command("audit"))
        assert {
            "invited",
            "case_assigned",
            "case_unassigned",
            "permissions_changed",
            "mfa_reset",
            "revoked",
            "reinvited",
        } <= {r["event"] for r in history}
        assert all("secret" not in r for r in history)
        command("queue")
        command("cases", "--query", case["reference"])
    finally:
        with factory.begin() as db:
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id == pair.session_id
                )
            )
            db.execute(delete(AdminSession).where(AdminSession.id == pair.session_id))
