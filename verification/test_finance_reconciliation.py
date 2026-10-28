"""Support review and statement matching cannot authorize or move money."""

# ruff: noqa: F401
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from api.modules.commerce import finance_cases as cases, payout_statement as statements
from api.modules.commerce.orchestration_models import FinanceCaseEvent
from verification.test_payouts import (
    payout_scope,
    available_scope,
    eligible_scope as eligible_scope,
    funded,
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
    reserve,
    balances,
    claim,
    observation,
    observe,
    User,
)

pytestmark = pytest.mark.integration


class Authority:
    def __init__(self, actor):
        self.actor = actor

    def authorize(self, db, actor, case, action):
        return actor.id == self.actor


def test_support_review_is_authorized_idempotent_and_never_unfreezes(eligible_scope):
    scope = eligible_scope
    request = reserve(scope)
    before = balances(scope)
    with scope.ctx[0].begin() as db:
        row = cases.open_case(db, "payout", UUID(request["id"]), "test_review")
        ident = row.id
        cases.open_case(db, "payout", row.target_id, "counterfact", financial_hold=True)
        assert row.financial_hold and row.revision == 1
        from api.modules.commerce.ledger import merchant_summary

        assert (
            merchant_summary(db, db.get(User, scope.ctx[1]))["reconciliation_required"]
            is True
        )
        assert (
            db.scalar(
                select(func.count(FinanceCaseEvent.id)).where(
                    FinanceCaseEvent.case_id == ident
                )
            )
            == 1
        )
    command = cases.Decision(client_id=uuid4(), expected_revision=1, action="keep_held")
    with scope.ctx[0].begin() as db:
        actor = db.get(User, scope.ctx[1])
        with pytest.raises(HTTPException) as denied:
            cases.decide(db, actor, ident, command)
        assert denied.value.status_code == 403
    with scope.ctx[0].begin() as db:
        actor = db.get(User, scope.ctx[1])
        authority = Authority(actor.id)  # Explicit test-only support authority.
        row = cases.decide(db, actor, ident, command, authority)
        assert row.state == "held" and row.financial_hold and row.revision == 2
        assert cases.decide(db, actor, ident, command, authority).revision == 2
        with pytest.raises(HTTPException):
            cases.decide(
                db,
                actor,
                ident,
                command.model_copy(update={"client_id": uuid4()}),
                authority,
            )
    assert balances(scope) == before
    with pytest.raises(ValidationError):
        cases.Decision(client_id=uuid4(), expected_revision=2, action="release")


def test_statement_matching_preserves_money_and_detects_missing_facts(eligible_scope):
    scope = eligible_scope
    request = reserve(scope)
    claim(scope, request["id"])
    with scope.ctx[0]() as db:
        start = db.scalar(select(func.clock_timestamp()))
    fact = observation(scope, request)
    observe(scope, fact)
    with scope.ctx[0]() as db:
        end = db.scalar(select(func.clock_timestamp()))
    before = balances(scope)
    statement = statements.TrustedStatement(
        provider=scope.provider,
        statement_id=str(uuid4()),
        window_start=start,
        window_end=end,
        complete=True,
        operations=[fact],
    )
    with scope.ctx[0].begin() as db:
        row = statements.reconcile(db, statement)
        assert row.report["passed"] and row.report["matched"] == 1
        assert row.report["financial_effects_applied"] is False
        assert row.report["bank_or_custody_settlement_confirmed"] is False
        assert statements.reconcile(db, statement).id == row.id
        with pytest.raises(HTTPException):
            statements.reconcile(db, statement.model_copy(update={"operations": []}))
    with scope.ctx[0].begin() as db:
        row = statements.reconcile(
            db,
            statement.model_copy(
                update={"statement_id": str(uuid4()), "operations": []}
            ),
        )
        assert not row.report["passed"] and len(row.report["missing_statement"]) == 1
    assert balances(scope) == before
    with pytest.raises(ValidationError):
        statements.TrustedStatement(**(statement.model_dump() | {"complete": False}))


@pytest.mark.parametrize(
    "kind", ["provider_response", "provider_conflict", "statement_audit"]
)
def test_case_rejects_missing_evidence_without_revision_change(eligible_scope, kind):
    scope = eligible_scope
    payout = reserve(scope)
    before = balances(scope)
    with scope.ctx[0].begin() as db:
        row = cases.open_case(db, "payout", UUID(payout["id"]), "test_evidence")
        ident = row.id
    with scope.ctx[0].begin() as db:
        actor = db.get(User, scope.ctx[1])
        with pytest.raises(HTTPException) as denied:
            cases.decide(
                db,
                actor,
                ident,
                cases.Decision(
                    client_id=uuid4(),
                    expected_revision=0,
                    action="record_evidence",
                    evidence_id=uuid4(),
                    evidence_kind=kind,
                ),
                Authority(actor.id),
            )
        assert denied.value.status_code == 404
        assert db.get(cases.FinanceCase, ident).revision == 0
        assert (
            db.scalar(
                select(func.count(FinanceCaseEvent.id)).where(
                    FinanceCaseEvent.case_id == ident
                )
            )
            == 0
        )
    assert balances(scope) == before


def test_case_rejects_real_receipt_from_another_payout(eligible_scope):
    from api.modules.commerce.payout_models import PayoutReceipt

    scope = eligible_scope
    first = reserve(scope)
    second = reserve(scope)
    claim(scope, second["id"])
    fact = observation(scope, second)
    observe(scope, fact)
    before = balances(scope)
    with scope.ctx[0].begin() as db:
        case = cases.open_case(db, "payout", UUID(first["id"]), "foreign_proof")
        evidence = db.scalar(
            select(PayoutReceipt).where(
                PayoutReceipt.provider == scope.provider,
                PayoutReceipt.event_id == fact.event_id,
            )
        )
        assert evidence is not None
        actor = db.get(User, scope.ctx[1])
        with pytest.raises(HTTPException) as denied:
            cases.decide(
                db,
                actor,
                case.id,
                cases.Decision(
                    client_id=uuid4(),
                    expected_revision=0,
                    action="record_evidence",
                    evidence_id=evidence.id,
                ),
                Authority(actor.id),
            )
        assert denied.value.status_code == 404 and case.revision == 0
    assert balances(scope) == before
