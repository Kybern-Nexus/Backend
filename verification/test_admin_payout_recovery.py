"""An audited retry buys one lookup, never another bank submission or reset."""

# ruff: noqa: F401,F811
import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.admin.commands import payout_lookup_limit
from api.modules.commerce import payout_dispatch as dispatch
from api.modules.commerce.execution_models import PayoutDispatch
from api.modules.commerce.payout_adapters import execute
from api.modules.commerce.payout_models import PayoutRequest
from api.v1.utils.config import settings
from verification.test_admin_boundaries import operator
from verification.test_payout_execution import (
    FakeAdapter,
    available_scope,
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
    work,
)

pytestmark = pytest.mark.integration


def test_audited_payout_recovery_grants_only_one_extra_lookup(eligible_scope, operator):
    scope = eligible_scope
    result = reserve(scope)
    ident = UUID(result["id"])
    first = FakeAdapter(scope, result, timeout=True)
    assert asyncio.run(execute(scope.ctx[0], ident, first))["state"] == "unknown"
    assert first.submits == 1
    client, factory, _, _, _, headers = operator
    maximum = settings.PAYOUT_LOOKUP_MAX_ATTEMPTS
    with factory.begin() as db:
        db.add(
            PayoutDispatch(
                payout_id=ident,
                phase="needs_review",
                attempts=maximum,
                updated_at=utcnow(),
            )
        )
    command = {
        "client_id": str(uuid4()),
        "expected_revision": 0,
        "reason": "Provider response requires another canonical lookup",
        "acknowledged": True,
    }
    url = f"/api/v1/admin/finance/payouts/{ident}/resume-lookup"
    response = client.post(url, json=command, headers=headers)
    assert response.status_code == 200, response.text
    assert client.post(url, json=command, headers=headers).json() == response.json()
    with factory() as db:
        assert db.get(PayoutDispatch, ident).attempts == maximum
        assert payout_lookup_limit(db, ident, maximum) == maximum + 1
        event = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.payout.recover",
                OutboxEvent.refs["payout_id"].astext == str(ident),
            )
        )
    assert event
    assert (
        jobs.consume(
            factory, event, {kind: dispatch.accept_event for kind in dispatch.EVENTS}
        )
        == "completed"
    )
    adapter = FakeAdapter(scope, result, missing=True)
    asyncio.run(
        dispatch.process_event(factory, event, adapters={scope.provider: adapter})
    )
    assert adapter.lookups == 1 and adapter.submits == 0
    with factory() as db:
        assert db.get(PayoutDispatch, ident).attempts == maximum + 1
        assert db.get(PayoutRequest, ident).state == "unknown"
