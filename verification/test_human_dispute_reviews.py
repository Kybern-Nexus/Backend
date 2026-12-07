"""Human authorization, original review clocks and no-money review decisions."""

# ruff: noqa: F401
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.modules.commerce import disputes, resolutions
from api.modules.commerce import human_decisions as human
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.commerce.human_models import DisputeHumanEvent as Event
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.user.models.user_model import User
from verification.receipt_cleanup import clear_receipt_work
from verification.test_item_disputes import (
    balances,
    buyer_cart,
    catalog,
    chat,
    funded_fixture,
    identity,
    open_dispute,
    opening,
    paid_dispute_scope,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def human_scope(funded):
    case = open_dispute(funded)
    staff = uuid4()
    with funded[0][0].begin() as db:
        db.add(
            User(
                id=staff,
                email=f"{staff}@example.test",
                first_name="Synthetic",
                last_name="Support",
                email_verified=True,
                is_active=True,
            )
        )
        disputes.escalate(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            disputes.Command(client_id=uuid4()),
            now=case["opened_at"] + timedelta(seconds=1),
        )

    class Trusted:
        def authorize(self, db, actor, row, action):
            return actor.id == staff and row.id == UUID(case["id"])

    yield funded, case, staff, Trusted()
    with funded[0][0].begin() as db:
        clear_receipt_work(db, [funded[0][2]])
        db.execute(
            delete(CheckoutOrder).where(CheckoutOrder.id == UUID(funded[1]["id"]))
        )
        from api.modules.admin.models import AdminUser

        db.execute(delete(AdminUser).where(AdminUser.marketplace_user_id == staff))
        db.execute(delete(User).where(User.id == staff))


def decision(
    scope,
    *,
    client=None,
    outcome="keep_without_refund",
    return_resolution=None,
    now=None,
    expected=None,
    authority=True,
):
    funded, case, staff, trusted = scope
    with funded[0][0].begin() as db:
        row = db.get(DisputeCase, UUID(case["id"]))
        return human.decide(
            db,
            db.get(User, staff),
            row.id,
            human.Decision(
                return_resolution=return_resolution,
                client_id=client or uuid4(),
                expected_version=expected or human.version(db, row),
                outcomes={funded[4]: outcome},
                reason="Human reviewed the exact evidence and case context",
            ),
            trusted if authority else None,
            now=now or case["opened_at"] + timedelta(seconds=2),
        )


def request(scope, *, client=None, now=None, actor=None, expected=None):
    funded, case, _, _ = scope
    with funded[0][0].begin() as db:
        row = db.get(DisputeCase, UUID(case["id"]))
        return human.request_review(
            db,
            db.get(User, actor or funded[0][2]),
            UUID(funded[1]["id"]),
            row.id,
            human.Review(
                client_id=client or uuid4(),
                expected_version=expected or human.version(db, row),
                reason="New material evidence and context require a fresh human review",
            ),
            now=now or case["opened_at"] + timedelta(seconds=3),
        )


def assess(scope, review_id, action="review_accepted", *, now=None):
    funded, case, staff, trusted = scope
    with funded[0][0].begin() as db:
        row = db.get(DisputeCase, UUID(case["id"]))
        return human.review(
            db,
            db.get(User, staff),
            row.id,
            UUID(review_id),
            human.ReviewDecision(
                client_id=uuid4(),
                expected_version=human.version(db, row),
                action=action,
                reason="Human assessed the new evidence and its relevance",
            ),
            trusted,
            now=now or case["opened_at"] + timedelta(seconds=4),
        )


def test_no_staff_authority_or_participant_claim_can_decide(human_scope):
    scope, case, staff, trusted = human_scope
    with pytest.raises(HTTPException) as error:
        decision(human_scope, authority=False)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException), scope[0][0].begin() as db:
        human.require(
            db,
            db.get(User, scope[0][2]),
            db.get(DisputeCase, UUID(case["id"])),
            "decide",
            trusted,
        )


def test_decision_waits_original_48h_and_late_worker_moves_no_money(human_scope):
    scope, case, *_ = human_scope
    before = balances(scope)
    d = decision(human_scope)
    assert d["state"] == "review_window" and d["review_until"] == d[
        "decided_at"
    ] + timedelta(hours=48)
    event = SimpleNamespace(
        refs={"order_id": scope[1]["id"], "case_id": case["id"], "decision_id": d["id"]}
    )
    with scope[0][0].begin() as db:
        row = db.get(DisputeCase, UUID(case["id"]))
        assert (
            human.summary(db, row, now=d["review_until"])["state"] == "decision_ready"
        )
        human.mature(db, event, now=d["review_until"])
        human.mature(db, event, now=d["review_until"])
        assert (
            db.scalar(
                select(func.count())
                .select_from(Event)
                .where(Event.target_id == UUID(d["id"]), Event.kind == "window_elapsed")
            )
            == 1
        )
    assert balances(scope) == before


def test_pending_and_accepted_reviews_hold_after_original_deadline(human_scope):
    scope, case, *_ = human_scope
    before = balances(scope)
    d = decision(human_scope)
    req = request(human_scope)
    assert req["state"] == "review_requested"
    accepted = assess(human_scope, req["reviews"][0]["id"])
    assert accepted["state"] == "under_review"
    with scope[0][0]() as db:
        assert (
            human.summary(
                db,
                db.get(DisputeCase, UUID(case["id"])),
                now=d["review_until"] + timedelta(days=4),
            )["state"]
            == "under_review"
        )
    revised = decision(
        human_scope,
        now=d["review_until"] + timedelta(days=4),
        outcome="return_for_refund",
    )
    assert revised["state"] == "review_window" and revised["id"] != d["id"]
    assert balances(scope) == before


def test_rejected_review_does_not_reset_original_clock(human_scope):
    d = decision(human_scope)
    req = request(human_scope)
    result = assess(
        human_scope,
        req["reviews"][0]["id"],
        "review_rejected",
        now=d["review_until"] + timedelta(seconds=1),
    )
    assert (
        result["state"] == "decision_ready"
        and result["review_until"] == d["review_until"]
    )
    assert (
        result["reviews"][0]["assessment_reason"]
        == "Human assessed the new evidence and its relevance"
    )


def test_review_is_exactly_once_per_party_and_closed_at_deadline(human_scope):
    d = decision(human_scope)
    client = uuid4()
    first = request(human_scope, client=client)
    assert first["state"] == "review_requested"
    assert (
        request(
            human_scope,
            client=client,
            expected=UUID(d["version"]),
            now=d["review_until"] + timedelta(days=1),
        )["id"]
        == d["id"]
    )
    with pytest.raises(HTTPException):
        request(human_scope)
    with pytest.raises(HTTPException):
        request(human_scope, actor=human_scope[0][0][1], now=d["review_until"])


def test_stale_human_version_and_casual_resolution_cannot_bypass_review(human_scope):
    scope, case, *_ = human_scope
    d = decision(human_scope)
    request(human_scope)
    with pytest.raises(HTTPException):
        decision(human_scope, expected=UUID(d["version"]))
    with pytest.raises(HTTPException), scope[0][0].begin() as db:
        resolutions.propose(
            db,
            db.get(User, scope[0][1]),
            UUID(scope[1]["id"]),
            UUID(case["id"]),
            resolutions.Propose(client_id=uuid4(), outcome="keep_without_refund"),
        )


def test_human_audit_reason_is_encrypted_and_events_immutable(human_scope):
    scope, case, *_ = human_scope
    d = decision(human_scope)
    with scope[0][0]() as db:
        row = db.get(Event, UUID(d["id"]))
        assert "Human reviewed" not in row.reason_ciphertext
    with pytest.raises(DBAPIError), scope[0][0].begin() as db:
        db.execute(
            update(Event)
            .where(Event.id == UUID(d["id"]))
            .values(review_until=d["review_until"] + timedelta(days=1))
        )
