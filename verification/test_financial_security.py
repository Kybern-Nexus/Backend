"""Signed-session bank privacy and actual staff MFA/assignment boundaries."""

# ruff: noqa: F401 - isolated financial fixture dependency chain
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.modules.admin.auth import admin_cookie_name
from api.modules.commerce import refund_bank
from api.modules.support import access
from api.modules.support.models import StaffElevation
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from main import app
from verification.test_refund_contracts import (
    Banks,
    buyer_cart,
    catalog,
    chat,
    funded_fixture,
    identity,
    paid_dispute_scope,
    prepare,
    prepared,
    refund_scope,
    scenario,
    work,
)
from verification.test_support_work import agent

pytestmark = pytest.mark.integration
ACCOUNT = "0123456789"
NAME = "private-bank-name-" + uuid4().hex
BENEFICIARY = "private-provider-beneficiary-" + uuid4().hex


@pytest.fixture
def financial(request, monkeypatch):
    async def resolve(self, code, number, reference):
        return refund_bank.Resolution(
            self.provider,
            code,
            number,
            NAME,
            BENEFICIARY,
            "synthetic-private-bank-resolution",
        )

    monkeypatch.setattr(Banks, "resolve", resolve)
    setup = request.getfixturevalue("refund_scope")
    funded, case, account, _ = setup
    prepare(setup)  # Reserve a synthetic refund; never call a money-movement adapter.
    factory = funded[0][0]
    tokens = {}
    outsider = uuid4()
    with factory.begin() as db:
        db.add(
            User(
                id=outsider,
                first_name="Synthetic",
                last_name="Unrelated",
                email=uuid4().hex + "@example.test",
                role=RoleType.BUYER,
                email_verified=True,
            )
        )
        db.flush()
        actors = {"buyer": funded[0][2], "seller": funded[0][1], "outsider": outsider}
        for label, ident in actors.items():
            tokens[label] = sessions.create(db, db.get(User, ident), settings).access

    def database():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    client = TestClient(app)
    try:
        yield factory, client, UUID(funded[1]["id"]), UUID(case["id"]), tokens, account
    finally:
        client.close()
        with factory.begin() as db:
            ids = db.query(BrowserSession.id).filter(
                BrowserSession.user_id.in_(actors.values())
            )
            db.execute(
                delete(RefreshCredential).where(RefreshCredential.session_id.in_(ids))
            )
            db.execute(
                delete(BrowserSession).where(
                    BrowserSession.user_id.in_(actors.values())
                )
            )
            db.execute(delete(User).where(User.id == outsider))


def cookie(token):
    return {"Cookie": sessions.cookie_names(settings)["access"] + "=" + token}


def private(result):
    assert result.headers["cache-control"] == "no-store, private"
    assert {"cookie", "origin"} <= {
        x.strip().lower() for x in result.headers["vary"].split(",")
    }


def no_secrets(result, *, account_name=False):
    assert ACCOUNT not in result.text and BENEFICIARY not in result.text
    if not account_name:
        assert NAME not in result.text
    assert "beneficiary_token" not in result.text
    assert "account_number" not in result.text


@pytest.mark.parametrize("principal", ["buyer", "seller"])
def test_refund_http_only_the_buyer_sees_masked_bank_details(financial, principal):
    _, client, order, _, tokens, _ = financial
    result = client.get(
        f"/api/v1/commerce/orders/{order}/refunds", headers=cookie(tokens[principal])
    )
    assert result.status_code == 200
    private(result)
    no_secrets(result, account_name=principal == "buyer")
    body = result.json()
    assert body["operations"]
    if principal == "buyer":
        assert body["bank"]["account_last_four"] == "6789"
        assert body["bank"]["account_name"] == NAME
        assert all("fee_minor" not in row for row in body["operations"])
        for line in body["sources"] + body["operations"]:
            for item in line["items"]:
                assert (
                    not {
                        "basis_after",
                        "commission_reversal_minor",
                        "provider_fee_reversal_cap",
                    }
                    & item.keys()
                )
    else:
        assert body["bank"] is None and not body["bank_verification_available"]


def test_unrelated_account_cannot_read_order_refund_or_dispute(financial):
    _, client, order, case, tokens, _ = financial
    for path in [
        f"/api/v1/commerce/orders/{order}/refunds",
        f"/api/v1/commerce/orders/{order}/disputes/{case}",
    ]:
        result = client.get(path, headers=cookie(tokens["outsider"]))
        assert result.status_code == 404
        private(result)
        no_secrets(result)
        assert "PRIVATE_DISPUTE_DETAIL" not in result.text


@pytest.mark.parametrize("principal", ["buyer", "seller", "outsider"])
def test_account_role_does_not_grant_support_case_access(financial, principal):
    _, client, _, case, tokens, _ = financial
    known = client.get(
        f"/api/v1/support/cases/{case}", headers=cookie(tokens[principal])
    )
    missing = client.get(
        f"/api/v1/support/cases/{uuid4()}", headers=cookie(tokens[principal])
    )
    # Marketplace credentials do not authenticate the separate staff boundary.
    assert known.status_code == missing.status_code == 401
    assert known.json() == missing.json()
    private(known)
    no_secrets(known)
    assert "PRIVATE_DISPUTE_DETAIL" not in known.text


def test_staff_needs_assignment_and_fresh_mfa_and_never_receives_bank_secret(
    financial, monkeypatch
):
    factory, client, _, case, _, _ = financial
    with agent(factory, monkeypatch) as (uid, pair):
        h = {"Cookie": admin_cookie_name() + "=" + pair.access}
        denied = client.get(f"/api/v1/support/cases/{case}", headers=h)
        missing = client.get(f"/api/v1/support/cases/{uuid4()}", headers=h)
        assert denied.status_code == missing.status_code == 403
        assert denied.json() == missing.json()
        with factory.begin() as db:
            access.assign(db, uid, case, "synthetic-security-operator")
        allowed = client.get(f"/api/v1/support/cases/{case}", headers=h)
        assert allowed.status_code == 200
        private(allowed)
        no_secrets(allowed)
        assert "PRIVATE_DISPUTE_DETAIL" in allowed.text
        with factory.begin() as db:
            db.execute(
                delete(StaffElevation).where(
                    StaffElevation.session_id == pair.session_id
                )
            )
        stale = client.get(f"/api/v1/support/cases/{case}", headers=h)
        assert stale.status_code == 403
        private(stale)
        no_secrets(stale)
        assert "PRIVATE_DISPUTE_DETAIL" not in stale.text
