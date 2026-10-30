"""Real case outcomes stay distinct from return proof and completed money movement."""

# ruff: noqa: F401
from datetime import timedelta
from uuid import UUID, uuid4
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from api.modules.commerce import disputes
from api.modules.commerce.dispute_models import DisputeCase
from api.v1.app.user.models.user_model import User
from verification.test_mutual_resolutions import propose, accept
from verification.test_human_dispute_reviews import (
    human_scope as human_scope,
    decision,
    request,
    assess,
)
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


def readiness(scope, case, *, now=None, actor=None):
    with scope[0][0]() as db:
        _, row = disputes.access(
            db,
            db.get(User, actor or scope[0][2]),
            UUID(scope[1]["id"]),
            UUID(case["id"]),
        )
        return disputes.view(db, row, now=now)["return_readiness"]


@pytest.mark.parametrize(
    "outcome,stage,required",
    [
        ("return_for_refund", "return_arrangements_pending", True),
        ("refund_without_return", "refund_processing_pending", False),
        ("keep_without_refund", "no_refund_agreed", False),
    ],
)
def test_mutual_exact_quantities_do_not_start_return_clock_or_move_money(
    funded, outcome, stage, required
):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    proposal = propose(funded, case, outcome=outcome)
    accept(funded, case, proposal)
    before = balances(funded)
    buyer = readiness(funded, case)
    assert buyer == readiness(funded, case, actor=funded[0][1])
    assert buyer["source"] == "mutual_agreement" and buyer["outcome_ready"]
    line = buyer["items"][0]
    assert line["quantity"] == "0.25" and line["stage"] == stage
    assert line["return_required"] is required
    assert line["return_delivery_verified_at"] is None
    assert line["seller_confirmation_due_at"] is None
    assert buyer["refund_quote"] is None
    assert not any(
        buyer[k]
        for k in [
            "bank_form_available",
            "return_instructions_available",
            "refund_completed",
            "funds_released",
            "stock_restored",
        ]
    )
    assert balances(funded) == before
    with funded[0][0]() as db:
        assert disputes.held_quantity(db, funded[4]) > 0


def test_proposal_alone_cannot_authorize_return_and_other_case_does_not_inherit(funded):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    proposal = propose(funded, case, outcome="return_for_refund")
    first = readiness(funded, case)
    assert first["source"] is None and not first["outcome_ready"]
    accept(funded, case, proposal)
    second = open_dispute(funded, opening(funded[4], "0.1"))
    assert readiness(funded, case)["outcome_ready"]
    assert not readiness(funded, second)["outcome_ready"]
    with funded[0][0]() as db:
        # List cards stay small; readiness is supplied only by authorized detail.
        assert "return_readiness" not in disputes.view(
            db, db.get(DisputeCase, UUID(case["id"])), messages=False
        )


def test_fresh_support_request_blocks_agreed_return_without_resetting_case(funded):
    case = open_dispute(funded)
    accept(funded, case, propose(funded, case, outcome="return_for_refund"))
    previous = readiness(funded, case)
    with funded[0][0].begin() as db:
        disputes.escalate(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Command(client_id=uuid4()),
            now=case["opened_at"] + timedelta(seconds=3),
        )
    current = readiness(funded, case)
    assert not current["outcome_ready"] and current["blockers"] == ["awaiting_support"]
    assert current["version"] != previous["version"]
    assert current["items"][0]["return_required"] is None


def test_human_exact_deadline_changes_projection_without_needing_worker(human_scope):
    funded, case, *_ = human_scope
    fact = decision(human_scope, outcome="return_for_refund")
    before = balances(funded)
    pending = readiness(
        funded, case, now=fact["review_until"] - timedelta(microseconds=1)
    )
    ready = readiness(funded, case, now=fact["review_until"])
    assert pending["blockers"] == ["review_window"] and not pending["outcome_ready"]
    assert ready["outcome_ready"] and ready["source"] == "human_decision"
    assert ready["version"] != pending["version"]
    assert ready["items"][0]["seller_confirmation_due_at"] is None
    assert balances(funded) == before


def test_new_evidence_review_keeps_return_blocked_past_original_deadline(human_scope):
    funded, case, *_ = human_scope
    fact = decision(human_scope, outcome="return_for_refund")
    reviewed = request(human_scope)
    after = fact["review_until"] + timedelta(days=1)
    pending = readiness(funded, case, now=after)
    assert not pending["outcome_ready"] and pending["blockers"] == ["review_requested"]
    assess(human_scope, reviewed["reviews"][0]["id"], action="review_accepted")
    current = readiness(funded, case, now=after)
    assert not current["outcome_ready"] and current["blockers"] == ["under_review"]


def test_declined_review_preserves_original_deadline_for_return(human_scope):
    funded, case, *_ = human_scope
    fact = decision(human_scope, outcome="refund_without_return")
    reviewed = request(human_scope)
    assess(human_scope, reviewed["reviews"][0]["id"], action="review_rejected")
    assert not readiness(
        funded, case, now=fact["review_until"] - timedelta(microseconds=1)
    )["outcome_ready"]
    current = readiness(funded, case, now=fact["review_until"])
    assert (
        current["outcome_ready"]
        and current["items"][0]["stage"] == "refund_processing_pending"
    )


def test_private_case_readiness_cannot_be_read_by_foreign_user(funded):
    case = open_dispute(funded)
    with pytest.raises(HTTPException) as error:
        with funded[0][0]() as db:
            disputes.access(
                db, SimpleNamespace(id=uuid4()), UUID(funded[1]["id"]), UUID(case["id"])
            )
    assert error.value.status_code == 404
