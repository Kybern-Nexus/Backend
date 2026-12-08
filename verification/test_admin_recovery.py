"""Operator recovery uses existing release scope; no financial provider is called."""

# ruff: noqa: F401,F811
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from api.infrastructure.jobs.models import OutboxEvent
from api.modules.admin.commands import AdminCommand
from api.modules.commerce.orchestration_models import ReleaseIntent
from api.modules.support.models import StaffAudit
from verification.test_admin_boundaries import operator
from verification.test_release_orchestration import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    received,
    release_work,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


def test_release_lookup_retry_is_exactly_once_audited_and_revision_checked(
    release_work, operator
):
    client, factory, uid, _, _, headers = operator
    ident = release_work.ident
    with factory.begin() as db:
        intent = db.get(ReleaseIntent, ident)
        intent.state = "needs_review"
        intent.submitted_at = release_work.at
        baseline = db.scalar(
            select(func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.event_type == "commerce.release.recover")
        )
    url = f"/api/v1/admin/finance/releases/{ident}/resume-lookup"
    command = {
        "client_id": str(uuid4()),
        "expected_revision": 0,
        "reason": "Canonical provider lookup approved for retry",
        "acknowledged": True,
    }
    response = client.post(url, json=command, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "pending"
    assert client.post(url, json=command, headers=headers).json() == response.json()
    assert (
        client.post(
            url,
            json={**command, "reason": "Changed reason for same command"},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            url, json={**command, "client_id": str(uuid4())}, headers=headers
        ).status_code
        == 409
    )
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.event_type == "commerce.release.recover")
            )
            == baseline + 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(AdminCommand)
                .where(AdminCommand.target_id == ident)
            )
            == 1
        )
        audit = db.scalar(
            select(StaffAudit).where(
                StaffAudit.user_id == uid, StaffAudit.event == "release_lookup_resumed"
            )
        )
        assert audit.facts["reason"] == command["reason"]
        assert db.get(ReleaseIntent, ident).state == "pending"


def test_release_case_recheck_requires_staff_csrf_revision_and_keeps_pending_hold(
    release_work, operator, monkeypatch
):
    from verification.test_release_orchestration import reviewed
    from api.modules.commerce import release_reconciliation
    from api.modules.commerce.orchestration_models import FinanceCase

    client, factory, uid, _, _, headers = operator
    _, case_id, revision = reviewed(release_work)
    calls = []

    async def pending(factory, ident, *, expected_revision=None):
        calls.append((ident, expected_revision))
        return {
            "status": "review_required",
            "changed": False,
            "reason": "provider_check_unavailable",
        }

    monkeypatch.setattr(release_reconciliation, "reconcile", pending)
    url = f"/api/v1/admin/finance/cases/{case_id}/reconcile-release"
    command = {
        "client_id": str(uuid4()),
        "expected_revision": revision,
        "reason": "Recheck existing provider credit",
        "acknowledged": True,
    }
    assert client.post(url, json=command).status_code == 403
    assert not calls
    assert (
        client.post(
            url, json={**command, "expected_revision": revision + 1}, headers=headers
        ).status_code
        == 409
    )
    assert not calls
    result = client.post(url, json=command, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "review_required"
    assert client.post(url, json=command, headers=headers).json() == result.json()
    assert calls == [(case_id, revision)]
    with factory() as db:
        assert db.get(FinanceCase, case_id).financial_hold
        assert (
            db.scalar(
                select(func.count())
                .select_from(AdminCommand)
                .where(
                    AdminCommand.target_id == case_id,
                    AdminCommand.action == "release_case_reconciled",
                )
            )
            == 1
        )
