"""Participant consent, physical proof, original clocks and no invented refunds."""

# ruff: noqa: F401
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update, delete
from sqlalchemy.exc import DBAPIError
from api.modules.commerce import returns, disputes, resolutions
from api.modules.commerce.return_models import ReturnEvent
from api.modules.commerce.dispute_models import DisputeCase
from api.v1.app.user.models.user_model import User
from verification.test_mutual_resolutions import propose, accept
from verification.test_human_dispute_reviews import human_scope as human_scope, decision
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


@pytest.fixture
def return_scope(funded):
    case = open_dispute(funded, opening(funded[4], "0.25"))
    accept(funded, case, propose(funded, case, outcome="return_for_refund"))
    return funded, case


def flow(scope, now=None):
    funded, case = scope
    with funded[0][0]() as db:
        return disputes.view(
            db,
            db.get(DisputeCase, UUID(case["id"])),
            now=now or case["opened_at"] + timedelta(seconds=10),
        )["return_flow"]


def act(
    scope,
    kind="proposed",
    *,
    client=None,
    actor=None,
    expected=None,
    ack=True,
    reason=None,
    now=None,
    proposal_id=None,
    instructions=None,
):
    funded, case = scope
    now = now or case["opened_at"] + timedelta(
        seconds={
            "proposed": 3,
            "accepted": 4,
            "seller_confirmed": 5,
            "seller_problem": 5,
        }[kind]
    )
    body = {
        "client_id": client or uuid4(),
        "expected_version": expected or flow(scope, now)["version"],
    }
    if kind == "proposed":
        command = returns.Propose(
            **body,
            instructions=instructions
            or "PRIVATE_RETURN_ADDRESS: bring the exact selected goods to the agreed pickup point.",
            seller_covers_return=True,
        )
    elif kind == "seller_problem":
        command = returns.Problem(
            **body,
            acknowledged=ack,
            reason=reason
            or "PRIVATE_RETURN_ISSUE: expected returned quantity was not in the parcel.",
        )
    else:
        command = returns.Acknowledge(**body, acknowledged=ack)
    with funded[0][0].begin() as db:
        user = db.get(User, actor or funded[0][2 if kind == "accepted" else 1])
        return returns.execute(
            db,
            user,
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            kind,
            command,
            proposal_id=proposal_id,
            now=now,
        )


def accepted(scope):
    p = act(scope)
    return act(scope, "accepted", proposal_id=UUID(p["proposal"]["id"]))


def verified(scope, *, client=None, authority=True, now=None, delivered_at=None):
    funded, case = scope
    now = now or case["opened_at"] + timedelta(hours=1)
    with funded[0][0].begin() as db:
        arrangement = db.scalar(
            select(ReturnEvent).where(
                ReturnEvent.case_id == UUID(case["id"]), ReturnEvent.kind == "accepted"
            )
        )

        class Trusted:
            def verify(self, db, row, entry, proof):
                return row.id == UUID(case["id"]) and entry.id == arrangement.id

        proof = returns.DeliveryProof(
            client_id=client or uuid4(),
            provider="synthetic",
            evidence_reference="private-carrier-proof",
            delivered_at=delivered_at or now - timedelta(minutes=10),
        )
        result = returns.verify_delivery(
            db,
            UUID(case["id"]),
            arrangement.id,
            proof,
            authority=Trusted() if authority else None,
            now=now,
        )
        return result.id, result.occurred_at, result.due_at


def test_proposal_exact_private_scope_requires_buyer_acknowledgement_and_replay(
    return_scope,
):
    funded, case = return_scope
    before = balances(funded)
    p = act(return_scope)
    assert (
        p["state"] == "review_terms" and p["proposal"]["items"][0]["quantity"] == "0.25"
    )
    with pytest.raises(HTTPException):
        act(return_scope, "accepted", proposal_id=UUID(p["proposal"]["id"]), ack=False)
    with pytest.raises(HTTPException) as error:
        act(
            return_scope,
            "accepted",
            proposal_id=UUID(p["proposal"]["id"]),
            actor=funded[0][1],
        )
    assert error.value.status_code == 403
    client = uuid4()
    expected = p["version"]
    a = act(
        return_scope,
        "accepted",
        client=client,
        expected=expected,
        proposal_id=UUID(p["proposal"]["id"]),
    )
    assert a["state"] == "awaiting_return" and a["seller_confirmation_due_at"] is None
    replay = act(
        return_scope,
        "accepted",
        client=client,
        expected=expected,
        proposal_id=UUID(p["proposal"]["id"]),
        now=case["opened_at"] + timedelta(days=1),
    )
    assert replay["accepted_at"] == a["accepted_at"] and balances(funded) == before
    with funded[0][0]() as db:
        rows = list(
            db.scalars(
                select(ReturnEvent).where(ReturnEvent.case_id == UUID(case["id"]))
            )
        )
        assert len(rows) == 2 and "PRIVATE_RETURN_ADDRESS" not in rows[0].ciphertext


def test_new_case_activity_stales_proposal_and_acceptance_does_not_rewrite_scope(
    return_scope,
):
    funded, case = return_scope
    p = act(return_scope)
    with funded[0][0].begin() as db:
        disputes.statement(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Statement(
                client_id=uuid4(),
                text="New relevant facts before agreeing the return instructions",
            ),
            now=case["opened_at"] + timedelta(seconds=4),
        )
    assert flow(return_scope)["proposal"]["stale"]
    with pytest.raises(HTTPException):
        act(
            return_scope,
            "accepted",
            expected=p["version"],
            proposal_id=UUID(p["proposal"]["id"]),
            now=case["opened_at"] + timedelta(seconds=5),
        )
    p2 = act(return_scope, now=case["opened_at"] + timedelta(seconds=6))
    act(
        return_scope,
        "accepted",
        proposal_id=UUID(p2["proposal"]["id"]),
        now=case["opened_at"] + timedelta(seconds=7),
    )
    with pytest.raises(HTTPException):
        act(return_scope, now=case["opened_at"] + timedelta(seconds=8))


def test_only_trusted_delivery_starts_one_original_three_day_clock(return_scope):
    funded, case = return_scope
    accepted(return_scope)
    with pytest.raises(HTTPException) as error:
        verified(return_scope, authority=False)
    assert error.value.status_code == 403
    client = uuid4()
    ident, at, due = verified(return_scope, client=client)
    assert due == at + timedelta(days=3)
    assert verified(return_scope, client=client)[0] == ident
    with pytest.raises(HTTPException):
        verified(return_scope, now=at + timedelta(hours=1))
    assert flow(return_scope, at)["state"] == "awaiting_seller_confirmation"
    assert (
        flow(return_scope, due - timedelta(microseconds=1))["state"]
        == "awaiting_seller_confirmation"
    )
    state = flow(return_scope, due)
    assert (
        state["state"] == "refund_processing_pending"
        and state["return_condition_satisfied"]
    )
    assert not state["refund_completed"] and not state["stock_restored"]


def test_seller_can_confirm_real_receipt_without_a_carrier_event_and_cannot_unconfirm(
    return_scope,
):
    funded, _ = return_scope
    accepted(return_scope)
    before = balances(funded)
    client = uuid4()
    expected = flow(return_scope)["version"]
    reply = act(return_scope, "seller_confirmed", client=client, expected=expected)
    assert (
        reply["state"] == "refund_processing_pending"
        and reply["return_delivery_verified_at"]
    )
    assert reply["seller_confirmation_due_at"] is None
    assert (
        act(return_scope, "seller_confirmed", client=client, expected=expected)["state"]
        == reply["state"]
    )
    with pytest.raises(HTTPException):
        act(return_scope, "seller_problem")
    assert balances(funded) == before


def test_problem_before_deadline_holds_return_after_late_worker_and_exact_boundary_rejects(
    return_scope,
):
    funded, case = return_scope
    accepted(return_scope)
    ident, at, due = verified(return_scope)
    before = balances(funded)
    act(return_scope, "seller_problem", now=due - timedelta(microseconds=1))
    event = SimpleNamespace(
        refs={
            "order_id": funded[1]["id"],
            "case_id": case["id"],
            "delivery_id": str(ident),
        }
    )
    with funded[0][0].begin() as db:
        returns.mature(db, event, now=due + timedelta(days=1))
    final = flow(return_scope, due + timedelta(days=1))
    assert (
        final["state"] == "problem_reported"
        and "PRIVATE_RETURN_ISSUE" in final["seller_response"]["reason"]
    )
    assert balances(funded) == before


def test_deadline_worker_is_idempotent_and_never_executes_money(return_scope):
    funded, case = return_scope
    accepted(return_scope)
    ident, at, due = verified(return_scope)
    before = balances(funded)
    event = SimpleNamespace(
        refs={
            "order_id": funded[1]["id"],
            "case_id": case["id"],
            "delivery_id": str(ident),
        }
    )
    with funded[0][0].begin() as db, pytest.raises(ValueError):
        returns.mature(db, event, now=due - timedelta(microseconds=1))
    with pytest.raises(HTTPException):
        act(return_scope, "seller_problem", now=due)
    for _ in range(2):
        with funded[0][0].begin() as db:
            returns.mature(db, event, now=due + timedelta(hours=1))
    with funded[0][0]() as db:
        assert (
            len(
                list(
                    db.scalars(
                        select(ReturnEvent).where(
                            ReturnEvent.case_id == UUID(case["id"]),
                            ReturnEvent.kind == "window_elapsed",
                        )
                    )
                )
            )
            == 1
        )
    assert (
        balances(funded) == before
        and not flow(return_scope, due + timedelta(hours=1))["funds_released"]
    )


def test_support_review_after_acceptance_preserves_physical_receipt_but_blocks_progress(
    return_scope,
):
    funded, case = return_scope
    accepted(return_scope)
    with funded[0][0].begin() as db:
        disputes.escalate(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Command(client_id=uuid4()),
            now=case["opened_at"] + timedelta(seconds=5),
        )
    ident, at, due = verified(return_scope)
    current = flow(return_scope, due)
    assert (
        current["state"] == "outcome_review_pending"
        and current["return_delivery_verified_at"] == at
    )
    assert not current["return_condition_satisfied"] and current["can_confirm"]
    factual = act(return_scope, "seller_confirmed", now=due + timedelta(seconds=1))
    assert factual["state"] == "outcome_review_pending"
    assert (
        not factual["return_condition_satisfied"]
        and factual["seller_response"]["kind"] == "seller_confirmed"
    )


def test_return_rows_are_immutable_and_foreign_users_have_no_access(return_scope):
    funded, case = return_scope
    act(return_scope)
    with funded[0][0]() as db:
        row = db.scalar(
            select(ReturnEvent).where(ReturnEvent.case_id == UUID(case["id"]))
        )
        ident = row.id
    for statement in [
        update(ReturnEvent).where(ReturnEvent.id == ident).values(data={}),
        delete(ReturnEvent).where(ReturnEvent.id == ident),
    ]:
        with funded[0][0].begin() as db, pytest.raises(DBAPIError):
            db.execute(statement)
            db.flush()
    with funded[0][0]() as db, pytest.raises(HTTPException) as error:
        disputes.access(
            db, SimpleNamespace(id=uuid4()), UUID(funded[1]["id"]), UUID(case["id"])
        )
    assert error.value.status_code == 404


def test_competing_seller_responses_serialize_without_overriding_each_other(
    return_scope,
):
    from concurrent.futures import ThreadPoolExecutor

    funded, _ = return_scope
    accepted(return_scope)
    expected = flow(return_scope)["version"]
    before = balances(funded)

    def attempt(kind):
        try:
            act(return_scope, kind, expected=expected)
            return 201
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, ["seller_confirmed", "seller_problem"])) == [
            201,
            409,
        ]
    assert flow(return_scope)["seller_response"]["kind"] in (
        "seller_confirmed",
        "seller_problem",
    )
    assert balances(funded) == before


def test_database_rejects_changed_return_quantity_or_buyer_proposal(return_scope):
    import copy

    funded, case = return_scope
    act(return_scope)
    for tamper in ("quantity", "actor"):
        with funded[0][0].begin() as db, pytest.raises(DBAPIError):
            original = db.scalar(
                select(ReturnEvent).where(ReturnEvent.case_id == UUID(case["id"]))
            )
            data = copy.deepcopy(original.data)
            if tamper == "quantity":
                data["items"][0]["quantity"] = "0.1"
            db.add(
                ReturnEvent(
                    id=uuid4(),
                    case_id=original.case_id,
                    actor_id=funded[0][2] if tamper == "actor" else original.actor_id,
                    client_id=uuid4(),
                    fingerprint="0" * 64,
                    sequence=2,
                    kind="proposed",
                    target_id=None,
                    data=data,
                    ciphertext=original.ciphertext,
                    occurred_at=original.occurred_at + timedelta(seconds=1),
                )
            )
            db.flush()


def test_human_review_preserves_already_received_exact_return_without_second_parcel(
    human_scope,
):
    funded, case, *_ = human_scope
    scope = (funded, case)
    accept(funded, case, propose(funded, case, outcome="return_for_refund"))
    accepted(scope)
    with funded[0][0].begin() as db:
        disputes.escalate(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Command(client_id=uuid4()),
            now=case["opened_at"] + timedelta(seconds=5),
        )
    d = decision(
        human_scope,
        outcome="return_for_refund",
        now=case["opened_at"] + timedelta(seconds=6),
    )
    recorded = act(
        scope, "seller_confirmed", now=case["opened_at"] + timedelta(seconds=7)
    )
    assert recorded["state"] == "outcome_review_pending"
    ready = flow(scope, d["review_until"])
    assert (
        ready["state"] == "refund_processing_pending"
        and ready["return_condition_satisfied"]
    )
    assert not ready["can_propose"] and ready["accepted_at"] == recorded["accepted_at"]
    assert (
        ready["return_delivery_verified_at"] == recorded["return_delivery_verified_at"]
    )
    assert not ready["refund_completed"]


@pytest.mark.parametrize(
    "resolution", ["accept_received_return", "replace_arrangements", "waive_return"]
)
def test_reviewed_return_problem_has_explicit_remedy_without_fabricated_payment(
    human_scope, resolution
):
    funded, case, *_ = human_scope
    scope = (funded, case)
    outcome = (
        "refund_without_return" if resolution == "waive_return" else "return_for_refund"
    )
    d = decision(
        human_scope,
        outcome="return_for_refund",
        now=case["opened_at"] + timedelta(seconds=2),
    )
    start = d["review_until"] + timedelta(seconds=1)
    p = act(scope, "proposed", now=start)
    act(
        scope,
        "accepted",
        proposal_id=UUID(p["proposal"]["id"]),
        now=start + timedelta(seconds=1),
    )
    act(scope, "seller_problem", now=start + timedelta(seconds=2))
    with funded[0][0].begin() as db:
        disputes.escalate(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Command(client_id=uuid4()),
            now=start + timedelta(seconds=3),
        )
    new = decision(
        human_scope,
        outcome=outcome,
        return_resolution=resolution,
        now=start + timedelta(seconds=4),
    )
    assert new["review_until"] - new["decided_at"] == timedelta(hours=48)
    current = flow(scope, new["review_until"])
    assert not current["refund_completed"]
    if resolution == "replace_arrangements":
        assert current["can_propose"] and current["state"] == "arrangements_pending"
        next_proposal = act(
            scope, "proposed", now=new["review_until"] + timedelta(seconds=1)
        )
        accepted_again = act(
            scope,
            "accepted",
            proposal_id=UUID(next_proposal["proposal"]["id"]),
            now=new["review_until"] + timedelta(seconds=2),
        )
        assert accepted_again["state"] == "awaiting_return"
        assert accepted_again["seller_confirmation_due_at"] is None
    elif resolution == "waive_return":
        from api.modules.commerce import refund_plans
        from api.modules.commerce.order_models import CheckoutOrder

        assert current["state"] == "no_return_required"
        assert not current["completed_item_ids"]
        with funded[0][0]() as db:
            plan = refund_plans.scope(
                db,
                db.get(CheckoutOrder, UUID(funded[1]["id"])),
                "dispute",
                UUID(case["id"]),
                now=new["review_until"],
            )
            assert plan["eligible"]
    else:
        assert current["return_condition_satisfied"]
        assert not current["can_propose"]
