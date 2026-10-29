"""Explicit two-party agreement on immutable case scope; all funds remain held."""

from typing import Literal
from uuid import UUID, uuid4
from pydantic import Field
from sqlalchemy import select, func
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from . import disputes, ledger
from .dispute_models import DisputeEntry
from .resolution_models import ResolutionProposal, ResolutionAcceptance
from .service import reject

OUTCOMES = {
    "refund_without_return": "Refund affected quantities without a return",
    "return_for_refund": "Return affected quantities for a refund",
    "keep_without_refund": "Keep the affected items without a refund",
}


class Propose(disputes.Command):
    outcome: Literal[
        "refund_without_return", "return_for_refund", "keep_without_refund"
    ]


class Accept(disputes.Command):
    acknowledged: bool = Field(strict=True)


class AcceptScope(Accept):
    proposal_id: UUID


def agreed(db, case_id):
    return db.scalar(
        select(ResolutionAcceptance).where(ResolutionAcceptance.case_id == case_id)
    )


def latest(db, case_id):
    return db.scalar(
        select(ResolutionProposal)
        .join(DisputeEntry, DisputeEntry.id == ResolutionProposal.entry_id)
        .where(ResolutionProposal.case_id == case_id)
        .order_by(DisputeEntry.sequence.desc())
        .limit(1)
    )


def activity(db, case_id):
    return db.scalar(
        select(func.coalesce(func.max(DisputeEntry.sequence), 0)).where(
            DisputeEntry.case_id == case_id
        )
    )


def fingerprint(actor, command):
    return ledger.digest(
        {"kind": "statement", "actor_id": str(actor), **command.model_dump(mode="json")}
    )


def public(db, proposal, acceptance=None):
    entry = db.get(DisputeEntry, proposal.entry_id)
    current = latest(db, proposal.case_id)
    # Any intervening statement, photo, support request or automatic escalation
    # requires a new proposal. Accepted records stay immutable after later activity.
    stale = not acceptance and (
        not current
        or current.id != proposal.id
        or activity(db, proposal.case_id) != entry.sequence
    )
    return {
        "id": str(proposal.id),
        "outcome": proposal.outcome,
        "policy_version": proposal.policy_version,
        "proposed_by": "buyer"
        if proposal.actor_id == db.get(disputes.DisputeCase, proposal.case_id).buyer_id
        else "seller",
        "created_at": proposal.created_at,
        "stale": bool(stale),
        "state": "agreed_pending_execution" if acceptance else "proposed",
        "accepted_at": acceptance.accepted_at if acceptance else None,
        "financial_execution_pending": bool(acceptance),
        "return_required": proposal.outcome == "return_for_refund",
        "refund_quote_available": False,
        "refund_completed": False,
        "funds_released": False,
        "scope": "all_affected_case_quantities",
        "original_delivery_policy": "proportional_for_seller_fault",
        "provider_fees_bearer": "seller",
        "return_shipping_payer": "seller_or_responsible_provider",
    }


def summary(db, case):
    accepted = agreed(db, case.id)
    proposal = (
        db.get(ResolutionProposal, accepted.proposal_id)
        if accepted
        else latest(db, case.id)
    )
    return public(db, proposal, accepted) if proposal else None


def replay_collision(db, case, client):
    if db.scalar(
        select(DisputeEntry.id).where(
            DisputeEntry.case_id == case.id, DisputeEntry.client_id == client
        )
    ):
        reject("This command belongs to another case action")


@observed("dispute.resolution.propose")
def propose(db, user, order_id, case_id, command, *, now=None):
    _, case = disputes.access(db, user, order_id, case_id, lock=True)
    old = db.scalar(
        select(ResolutionProposal).where(
            ResolutionProposal.case_id == case.id,
            ResolutionProposal.client_id == command.client_id,
        )
    )
    hashed = fingerprint(user.id, command)
    if old:
        if old.fingerprint != hashed or old.actor_id != user.id:
            reject("This resolution command changed")
        accepted = agreed(db, case.id)
        return public(
            db, old, accepted if accepted and accepted.proposal_id == old.id else None
        )
    replay_collision(db, case, command.client_id)
    from .human_decisions import latest as human_latest
    if human_latest(db,case.id):reject("A human decision requires the decision-review workflow")
    if agreed(db, case.id):
        reject("A resolution has already been agreed")
    if (
        db.scalar(
            select(func.count())
            .select_from(ResolutionProposal)
            .where(ResolutionProposal.case_id == case.id)
        )
        >= 100
    ):
        reject("This case has reached its proposal limit. Request support.", 429)
    now = now or utcnow()
    entry = disputes.append(
        db,
        case,
        user.id,
        "statement",
        command,
        text="Resolution proposed: "
        + OUTCOMES[command.outcome]
        + ". The other participant must explicitly accept.",
        now=now,
    )
    row = ResolutionProposal(
        id=uuid4(),
        case_id=case.id,
        entry_id=entry.id,
        actor_id=user.id,
        client_id=command.client_id,
        fingerprint=hashed,
        outcome=command.outcome,
        policy_version="dispute-resolution-v1",
        created_at=now,
    )
    db.add(row)
    db.flush()
    return public(db, row)


@observed("dispute.resolution.accept")
def accept(db, user, order_id, case_id, proposal_id, command, *, now=None):
    _, case = disputes.access(db, user, order_id, case_id, lock=True)
    scoped = AcceptScope(**command.model_dump(), proposal_id=proposal_id)
    hashed = fingerprint(user.id, scoped)
    old = db.scalar(
        select(ResolutionAcceptance).where(
            ResolutionAcceptance.case_id == case.id,
            ResolutionAcceptance.client_id == command.client_id,
        )
    )
    if old:
        if old.fingerprint != hashed or old.actor_id != user.id:
            reject("This resolution command changed")
        return public(db, db.get(ResolutionProposal, old.proposal_id), old)
    replay_collision(db, case, command.client_id)
    from .human_decisions import latest as human_latest
    if human_latest(db,case.id):reject("A human decision requires the decision-review workflow")
    if not command.acknowledged:
        reject("Review and explicitly accept the resolution", 422)
    proposal = db.scalar(
        select(ResolutionProposal).where(
            ResolutionProposal.id == proposal_id, ResolutionProposal.case_id == case.id
        )
    )
    if not proposal:
        reject("Resolution proposal unavailable", 404)
    if proposal.actor_id == user.id:
        reject("The other participant must accept this proposal")
    if agreed(db, case.id):
        reject("A resolution has already been agreed")
    if public(db, proposal)["stale"]:
        reject("New case activity requires a fresh resolution proposal")
    now = now or utcnow()
    entry = disputes.append(
        db,
        case,
        user.id,
        "statement",
        scoped,
        text="Resolution explicitly accepted: "
        + OUTCOMES[proposal.outcome]
        + ". Processing remains pending; funds have not moved.",
        now=now,
    )
    row = ResolutionAcceptance(
        id=uuid4(),
        case_id=case.id,
        proposal_id=proposal.id,
        entry_id=entry.id,
        actor_id=user.id,
        client_id=command.client_id,
        fingerprint=hashed,
        accepted_at=now,
    )
    db.add(row)
    db.flush()
    return public(db, proposal, row)
