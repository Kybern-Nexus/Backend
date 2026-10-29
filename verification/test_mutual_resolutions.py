"""Two participants explicitly agree; authoritative money and scope stay unchanged."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, func, update, delete
from sqlalchemy.exc import DBAPIError
from api.modules.commerce import disputes, resolutions, evidence
from api.modules.commerce.resolution_models import (
    ResolutionProposal,
    ResolutionAcceptance,
)
from api.modules.commerce.dispute_models import DisputeEntry, DisputeCase
from api.v1.app.user.models.user_model import User
from verification.test_item_disputes import (
    funded_fixture,
    paid_dispute_scope,
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
    opening,
    open_dispute,
    balances,
)

pytestmark = pytest.mark.integration


def propose(
    scope, case, *, actor=None, client=None, outcome="refund_without_return", now=None
):
    with scope[0][0].begin() as db:
        return resolutions.propose(
            db,
            db.get(User, actor or scope[0][1]),
            UUID(scope[1]["id"]),
            UUID(case["id"]),
            resolutions.Propose(client_id=client or uuid4(), outcome=outcome),
            now=now or case["opened_at"] + timedelta(seconds=1),
        )


def accept(scope, case, proposal, *, actor=None, client=None, ack=True, now=None):
    with scope[0][0].begin() as db:
        return resolutions.accept(
            db,
            db.get(User, actor or scope[0][2]),
            UUID(scope[1]["id"]),
            UUID(case["id"]),
            UUID(proposal["id"]),
            resolutions.Accept(client_id=client or uuid4(), acknowledged=ack),
            now=now or case["opened_at"] + timedelta(seconds=2),
        )


@pytest.mark.parametrize("outcome", list(resolutions.OUTCOMES))
def test_explicit_outcome_is_agreed_for_exact_case_without_money_movement(
    funded, outcome
):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    before = balances(funded)
    proposal = propose(funded, case, outcome=outcome)
    assert proposal["state"] == "proposed" and not proposal["stale"]
    assert not proposal["refund_quote_available"]
    result = accept(funded, case, proposal)
    assert result["state"] == "agreed_pending_execution"
    assert result["outcome"] == outcome
    assert not result["refund_completed"] and not result["funds_released"]
    assert result["return_required"] == (outcome == "return_for_refund")
    assert balances(funded) == before
    with funded[0][0]() as db:
        view = disputes.view(db, db.get(DisputeCase, UUID(case["id"])))
        assert (
            view["state"] == "resolution_agreed"
            and view["resolution"]["id"] == proposal["id"]
        )
        assert view["items"][0]["quantity"] == "0.25"
        assert view["escalation_due_at"] == case["escalation_due_at"]
        assert disputes.held_quantity(db, funded[4]) > 0


def test_buyer_proposal_needs_explicit_seller_approval(funded):
    case = open_dispute(funded)
    proposal = propose(funded, case, actor=funded[0][2])
    with pytest.raises(HTTPException):
        accept(funded, case, proposal)
    result = accept(funded, case, proposal, actor=funded[0][1])
    assert result["state"] == "agreed_pending_execution"


def test_acknowledgement_is_strict_and_self_acceptance_forbidden(funded):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    with pytest.raises(HTTPException):
        accept(funded, case, proposal, actor=funded[0][1])
    with pytest.raises(HTTPException):
        accept(funded, case, proposal, ack=False)
    with pytest.raises(ValidationError):
        resolutions.Accept(client_id=uuid4(), acknowledged="yes")


def test_proposal_and_acceptance_exact_retry_survive_later_activity(funded):
    case = open_dispute(funded)
    pkey = uuid4()
    akey = uuid4()
    proposal = propose(funded, case, client=pkey)
    assert propose(funded, case, client=pkey) == proposal
    agreed = accept(funded, case, proposal, client=akey)
    with funded[0][0].begin() as db:
        disputes.statement(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Statement(
                client_id=uuid4(),
                text="Later statement does not rewrite the recorded agreement",
            ),
            now=case["opened_at"] + timedelta(seconds=3),
        )
    assert accept(funded, case, proposal, client=akey) == agreed
    with pytest.raises(HTTPException):
        accept(funded, case, proposal, client=akey, ack=False)
    with pytest.raises(HTTPException):
        propose(funded, case, client=pkey, outcome="keep_without_refund")
    with pytest.raises(HTTPException):
        propose(funded, case)
    with pytest.raises(HTTPException):
        accept(funded, case, proposal)


@pytest.mark.parametrize("activity", ["statement", "support", "photo", "expiry"])
def test_new_case_activity_stales_proposal(funded, activity):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    later = case["opened_at"] + timedelta(seconds=2)
    with funded[0][0].begin() as db:
        user = db.get(User, funded[0][2])
        oid = UUID(funded[1]["id"])
        cid = UUID(case["id"])
        if activity == "statement":
            disputes.statement(
                db,
                user,
                oid,
                cid,
                disputes.Statement(
                    client_id=uuid4(), text="Please consider this new material context"
                ),
                now=later,
            )
        elif activity == "support":
            disputes.escalate(
                db, user, oid, cid, disputes.Command(client_id=uuid4()), now=later
            )
        elif activity == "photo":
            from verification.test_dispute_evidence import image

            evidence.upload(db, user, oid, cid, uuid4(), image(), now=later)
        else:
            later = case["escalation_due_at"]
            disputes.expire(
                db,
                SimpleNamespace(refs={"order_id": str(oid), "case_id": str(cid)}),
                now=later,
            )
    with pytest.raises(HTTPException):
        accept(funded, case, proposal, now=later + timedelta(seconds=1))
    updated = propose(funded, case, now=later + timedelta(seconds=2))
    assert not updated["stale"]


def test_replacement_proposal_supersedes_and_old_retry_does_not_change_it(funded):
    case = open_dispute(funded)
    oldkey = uuid4()
    first = propose(funded, case, client=oldkey)
    second = propose(
        funded,
        case,
        outcome="return_for_refund",
        now=case["opened_at"] + timedelta(seconds=2),
    )
    assert propose(funded, case, client=oldkey)["stale"]
    with pytest.raises(HTTPException):
        accept(funded, case, first)
    accept(funded, case, second, now=case["opened_at"] + timedelta(seconds=3))
    old = propose(funded, case, client=oldkey)
    assert old["state"] == "proposed" and old["outcome"] == first["outcome"]


def test_nonparticipant_and_foreign_case_are_unavailable(funded):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    with pytest.raises(HTTPException) as error, funded[0][0].begin() as db:
        resolutions.propose(
            db,
            SimpleNamespace(id=uuid4()),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            resolutions.Propose(client_id=uuid4(), outcome="keep_without_refund"),
        )
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error, funded[0][0].begin() as db:
        resolutions.accept(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            uuid4(),
            UUID(proposal["id"]),
            resolutions.Accept(client_id=uuid4(), acknowledged=True),
        )
    assert error.value.status_code == 404


def test_existing_statement_command_cannot_be_reused_as_proposal(funded):
    case = open_dispute(funded)
    client = uuid4()
    with funded[0][0].begin() as db:
        disputes.statement(
            db,
            db.get(User, funded[0][1]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Statement(
                client_id=client, text="A normal statement is not a resolution action"
            ),
            now=case["opened_at"] + timedelta(seconds=1),
        )
    with pytest.raises(HTTPException):
        propose(funded, case, client=client)


def test_identical_concurrent_acceptance_has_one_agreement(funded):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    client = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(
            pool.map(lambda _: accept(funded, case, proposal, client=client), range(2))
        )
    assert rows[0] == rows[1]
    with funded[0][0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ResolutionAcceptance)
                .where(ResolutionAcceptance.case_id == UUID(case["id"]))
            )
            == 1
        )


@pytest.mark.parametrize("target", ["proposal", "acceptance"])
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_resolution_audit_is_immutable(funded, target, operation):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    accept(funded, case, proposal)
    model = ResolutionProposal if target == "proposal" else ResolutionAcceptance
    with pytest.raises(DBAPIError), funded[0][0].begin() as db:
        query = (
            delete(model)
            if operation == "delete"
            else update(model).values(fingerprint="0" * 64)
        )
        db.execute(query.where(model.case_id == UUID(case["id"])))


def test_agreement_prevents_late_automatic_winner_or_escalation(funded):
    case = open_dispute(funded)
    proposal = propose(funded, case)
    accept(funded, case, proposal)
    before = balances(funded)
    with funded[0][0].begin() as db:
        disputes.expire(
            db,
            SimpleNamespace(refs={"order_id": funded[1]["id"], "case_id": case["id"]}),
            now=case["escalation_due_at"],
        )
        assert not db.scalar(
            select(DisputeEntry.id).where(
                DisputeEntry.case_id == UUID(case["id"]),
                DisputeEntry.kind == "auto_escalated",
            )
        )
    assert balances(funded) == before
