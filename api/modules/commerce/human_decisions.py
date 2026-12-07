"""Human-only decisions, original 48-hour reviews and fail-closed staff authority."""

from datetime import timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.admin.models import AdminUser
from api.modules.catalog.observability import observed
from api.modules.conversations.crypto import open_text, seal
from api.modules.support.access import marketplace_actor_id
from api.v1.app.store.models.store_model import Store

from . import disputes, ledger
from .dispute_models import DisputeCase, DisputeEntry, DisputeItem
from .human_models import DisputeHumanEvent as Event
from .order_models import CheckoutOrder
from .service import reject

AUTHORITY = None  # E-04 supplies a server-side implementation; never a client flag.
NAMESPACE = UUID("542e78c7-593c-47fa-90e8-18119ee12454")


class Authority(Protocol):
    def authorize(self, db, actor, case, action) -> bool: ...


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_version: UUID


class Decision(Command):
    outcomes: dict[
        UUID,
        Literal["refund_without_return", "return_for_refund", "keep_without_refund"],
    ] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=10, max_length=8000)
    return_resolution: (
        Literal["accept_received_return", "waive_return", "replace_arrangements"] | None
    ) = None


class Review(Command):
    reason: str = Field(min_length=20, max_length=8000)
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=16)


class ReviewDecision(Command):
    action: Literal["review_accepted", "review_rejected"]
    reason: str = Field(min_length=10, max_length=8000)


def events(db, case_id):
    return list(
        db.scalars(
            select(Event).where(Event.case_id == case_id).order_by(Event.sequence)
        )
    )


def latest(db, case_id):
    return db.scalar(
        select(Event)
        .where(Event.case_id == case_id, Event.kind == "decision")
        .order_by(Event.sequence.desc())
        .limit(1)
    )


def version(db, case):
    ids = [
        str(x)
        for x in db.scalars(
            select(DisputeEntry.id)
            .where(DisputeEntry.case_id == case.id)
            .order_by(DisputeEntry.sequence)
        )
    ]
    ids += [str(x.id) for x in events(db, case.id)]
    return uuid5(NAMESPACE, ledger.digest([str(case.id), ids]))


def return_revision_available(db, case, *, now=None):
    from .return_models import ReturnEvent

    previous = latest(db, case.id)
    if not previous or summary(db, case, now=now)["state"] != "decision_ready":
        return False
    rows = list(
        db.scalars(
            select(ReturnEvent)
            .where(ReturnEvent.case_id == case.id)
            .order_by(ReturnEvent.sequence)
        )
    )
    returned = [
        e
        for e in rows
        if e.kind in {"delivery_verified", "seller_confirmed", "seller_problem"}
    ]
    return bool(
        any(
            e.sequence > previous.data.get("baseline_return_sequence", 0)
            and e.occurred_at > previous.occurred_at
            for e in rows
        )
        and db.scalar(
            select(DisputeEntry.id).where(
                DisputeEntry.case_id == case.id,
                DisputeEntry.kind == "support_requested",
                DisputeEntry.occurred_at
                > max([previous.occurred_at] + [e.occurred_at for e in returned]),
            )
        )
    )


def binding(case, event):
    return f"v1:human-case:{case.store_id}:{case.buyer_id}:{case.order_id}:{case.id}:{event.id}:{event.kind}:{event.staff_actor_id or event.actor_id}"


def summary(db, case, *, now=None):
    now = now or utcnow()
    rows = events(db, case.id)
    decisions = [e for e in rows if e.kind == "decision"]
    if not decisions:
        return None
    decision = decisions[-1]
    requests = [
        e for e in rows if e.kind == "review_requested" and e.target_id == decision.id
    ]
    assessments = {
        e.target_id: e for e in rows if e.kind in ("review_accepted", "review_rejected")
    }
    states = {
        e.target_id: e.kind
        for e in rows
        if e.kind in ("review_accepted", "review_rejected")
    }
    pending = any(e.id not in states for e in requests)
    accepted = any(states.get(e.id) == "review_accepted" for e in requests)
    state = (
        "under_review"
        if accepted
        else "review_requested"
        if pending
        else "review_window"
        if now < decision.review_until
        else "decision_ready"
    )
    return {
        "id": str(decision.id),
        "version": str(version(db, case)),
        "state": state,
        "decided_at": decision.occurred_at,
        "review_until": decision.review_until,
        "reason": open_text(decision.reason_ciphertext, binding(case, decision)),
        "outcomes": decision.data["outcomes"],
        "return_resolution": decision.data.get("return_resolution"),
        "can_request_review": now < decision.review_until,
        "reviews": [
            {
                "id": str(e.id),
                "author": "buyer" if e.actor_id == case.buyer_id else "seller",
                "state": states.get(e.id, "pending"),
                "reason": open_text(e.reason_ciphertext, binding(case, e)),
                "submitted_at": e.occurred_at,
                "assessment_reason": open_text(
                    assessments[e.id].reason_ciphertext,
                    binding(case, assessments[e.id]),
                )
                if e.id in assessments
                else None,
                "assessed_at": assessments[e.id].occurred_at
                if e.id in assessments
                else None,
            }
            for e in requests
        ],
        "funds_held": True,
        "refund_completed": False,
        "funds_released": False,
    }


def require(db, actor, case, action, authority=None):
    authority = authority if authority is not None else AUTHORITY
    store = db.get(Store, case.store_id) if case else None
    if (
        not case
        or not actor
        or getattr(actor, "is_active", False) is not True
        or not store
        or marketplace_actor_id(actor) in (case.buyer_id, store.owner_id)
        or authority is None
        or authority.authorize(db, actor, case, action) is not True
    ):
        # Match the staff MFA/permission/assignment denial: a missing case must
        # not reveal a different boundary to an unassigned or uninvited actor.
        reject("Verified support access is required", 403)
    return authority


def locked_staff(db, actor, case_id, action, authority):
    stub = db.get(DisputeCase, case_id)
    authority = require(db, actor, stub, action, authority)
    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == stub.order_id).with_for_update()
    )
    require(db, actor, stub, action, authority)
    return stub


def replay(db, case, actor, command, kind, target=None):
    hashed = ledger.digest(
        {
            "kind": kind,
            "actor": str(actor.id),
            "target": str(target) if target else None,
            **command.model_dump(mode="json", exclude_none=True),
        }
    )
    old = db.scalar(
        select(Event).where(
            Event.case_id == case.id, Event.client_id == command.client_id
        )
    )
    if old and (
        old.fingerprint != hashed or (old.staff_actor_id or old.actor_id) != actor.id
    ):
        reject("This human-review command changed")
    return old, hashed


def append(
    db,
    case,
    actor,
    command,
    kind,
    hashed,
    *,
    now,
    target=None,
    data=None,
    review_until=None,
):
    rows = events(db, case.id)
    if len(rows) >= 1000:
        reject("This case requires an extended support review", 429)
    last = max(
        [case.opened_at]
        + [e.occurred_at for e in rows]
        + list(
            db.scalars(
                select(DisputeEntry.occurred_at).where(DisputeEntry.case_id == case.id)
            )
        )
    )
    if now < last:
        reject("Human review cannot precede recorded case history")
    row = Event(
        id=uuid4(),
        case_id=case.id,
        actor_id=actor.id if actor and not isinstance(actor, AdminUser) else None,
        staff_actor_id=actor.id if isinstance(actor, AdminUser) else None,
        client_id=command.client_id,
        fingerprint=hashed,
        sequence=len(rows) + 1,
        kind=kind,
        target_id=target,
        data=data or {},
        occurred_at=now,
        review_until=review_until,
    )
    reason = getattr(command, "reason", None)
    if reason:
        row.reason_ciphertext = seal(reason, binding(case, row))
    db.add(row)
    db.flush()
    return row


@observed("dispute.human.decide")
def decide(db, actor, case_id, command, authority=None, *, now=None):
    case = locked_staff(db, actor, case_id, "decide", authority)
    now = now or utcnow()
    old, hashed = replay(db, case, actor, command, "decision")
    if old:
        return summary(db, case, now=now)
    if command.expected_version != version(db, case):
        reject("Case activity changed; review the latest evidence")
    expected = set(
        db.scalars(select(DisputeItem.item_id).where(DisputeItem.case_id == case.id))
    )
    if set(command.outcomes) != expected:
        reject("Decide every affected case item exactly once", 422)
    from .resolutions import agreed

    if agreed(db, case.id) and not disputes.support_requested(db, case):
        reject(
            "An agreed resolution requires a new explicit support request before human intervention"
        )
    from .return_models import ReturnEvent

    return_rows = list(
        db.scalars(
            select(ReturnEvent)
            .where(ReturnEvent.case_id == case.id)
            .order_by(ReturnEvent.sequence)
        )
    )
    returned = [
        e
        for e in return_rows
        if e.kind in {"delivery_verified", "seller_confirmed", "seller_problem"}
    ]
    if command.return_resolution == "accept_received_return" and not returned:
        reject("Received-return resolution requires actual return evidence")
    if command.return_resolution == "waive_return" and (
        "refund_without_return" not in command.outcomes.values()
        or "return_for_refund" in command.outcomes.values()
    ):
        reject("A return waiver must explicitly decide refund without return")
    previous = latest(db, case.id)
    if previous:
        current = summary(db, case, now=now)
        fresh_return_issue = (
            command.return_resolution is not None
            and return_revision_available(db, case, now=now)
        )
        if not fresh_return_issue and (
            current["state"] != "under_review"
            or any(x["state"] == "pending" for x in current["reviews"])
        ):
            reject(
                "A superseding decision requires accepted reviews and no unreviewed requests"
            )
    elif not (
        case.financial_review_required
        or now >= case.escalation_due_at
        or db.scalar(
            select(DisputeEntry.id)
            .where(
                DisputeEntry.case_id == case.id,
                DisputeEntry.kind.in_(["support_requested", "auto_escalated"]),
            )
            .limit(1)
        )
    ):
        reject("This case has not requested human support")
    row = append(
        db,
        case,
        actor,
        command,
        "decision",
        hashed,
        now=now,
        target=previous.id if previous else None,
        data={
            "outcomes": {str(k): v for k, v in command.outcomes.items()},
            "return_resolution": command.return_resolution,
            "baseline_return_sequence": max([0] + [e.sequence for e in return_rows]),
            "return_arrangement_ids": list({str(e.target_id) for e in returned}),
            "baseline_sequence": db.scalar(
                select(func.max(DisputeEntry.sequence)).where(
                    DisputeEntry.case_id == case.id
                )
            ),
        },
        review_until=now + timedelta(hours=48),
    )
    jobs.schedule(
        db,
        "commerce.dispute.review_due",
        {"order_id": case.order_id, "case_id": case.id, "decision_id": row.id},
        row.review_until,
    )
    return summary(db, case, now=now)


@observed("dispute.human.request_review")
def request_review(db, user, order_id, case_id, command, *, now=None):
    _, case = disputes.access(db, user, order_id, case_id, lock=True)
    now = now or utcnow()
    old, hashed = replay(db, case, user, command, "review_requested")
    if old:
        return summary(db, case, now=now)
    decision = latest(db, case.id)
    if not decision or now >= decision.review_until:
        reject("The original decision review window is not open")
    if command.expected_version != version(db, case):
        reject("Review the latest decision and case activity")
    if any(
        e.kind == "review_requested"
        and e.actor_id == user.id
        and e.target_id == decision.id
        for e in events(db, case.id)
    ):
        reject("Your review request for this decision is already recorded")
    if len(set(command.evidence_ids)) != len(command.evidence_ids):
        reject("Select each evidence entry once", 422)
    for ident in command.evidence_ids:
        entry = db.get(DisputeEntry, ident)
        if (
            not entry
            or entry.case_id != case.id
            or entry.sequence <= decision.data["baseline_sequence"]
        ):
            reject("Review evidence must be new activity in this case", 422)
    append(
        db,
        case,
        user,
        command,
        "review_requested",
        hashed,
        now=now,
        target=decision.id,
        data={"evidence_ids": [str(x) for x in command.evidence_ids]},
    )
    return summary(db, case, now=now)


@observed("dispute.human.review")
def review(db, actor, case_id, request_id, command, authority=None, *, now=None):
    case = locked_staff(db, actor, case_id, "review", authority)
    now = now or utcnow()
    old, hashed = replay(db, case, actor, command, command.action, request_id)
    if old:
        return summary(db, case, now=now)
    if command.expected_version != version(db, case):
        reject("Case activity changed; refresh before reviewing")
    request = db.get(Event, request_id)
    decision = latest(db, case.id)
    if (
        not request
        or request.case_id != case.id
        or request.kind != "review_requested"
        or not decision
        or request.target_id != decision.id
    ):
        reject("Current review request unavailable", 404)
    if db.scalar(
        select(Event.id)
        .where(
            Event.target_id == request.id,
            Event.kind.in_(["review_accepted", "review_rejected"]),
        )
        .limit(1)
    ):
        reject("This review request was already assessed")
    append(db, case, actor, command, command.action, hashed, now=now, target=request.id)
    return summary(db, case, now=now)


@observed("dispute.human.deadline")
def mature(db, event, *, now=None):
    now = now or utcnow()
    case = db.get(DisputeCase, UUID(event.refs["case_id"]))
    if not case or str(case.order_id) != event.refs["order_id"]:
        return
    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == case.order_id).with_for_update()
    )
    decision = db.get(Event, UUID(event.refs["decision_id"]))
    if (
        not decision
        or decision.case_id != case.id
        or decision.kind != "decision"
        or now < decision.review_until
    ):
        raise ValueError("Decision review deadline is not due")
    if latest(db, case.id).id != decision.id:
        return
    key = uuid5(decision.id, "review-window-elapsed")
    if db.scalar(
        select(Event.id).where(Event.case_id == case.id, Event.client_id == key)
    ):
        return
    command = Command(client_id=key, expected_version=version(db, case))
    append(
        db,
        case,
        None,
        command,
        "window_elapsed",
        ledger.digest({"decision_id": str(decision.id)}),
        now=now,
        target=decision.id,
    )
