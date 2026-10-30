"""Return agreement and receipt conditions, with no bank or money capability."""

from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.conversations.crypto import open_text, seal
from api.v1.app.store.models.store_model import Store

from . import disputes, human_decisions, ledger, return_readiness
from .order_models import CheckoutOrder
from .return_models import ReturnEvent as Event
from .service import reject

DELIVERY_AUTHORITY = (
    None  # A server-side verified-carrier adapter, never a browser flag.
)
NAMESPACE = UUID("c228fd79-6cca-46d6-b67f-214a41e34d14")


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_version: UUID


class Propose(Command):
    instructions: str = Field(min_length=20, max_length=2000)
    seller_covers_return: bool = Field(strict=True)


class Acknowledge(Command):
    acknowledged: bool = Field(strict=True)


class Problem(Acknowledge):
    reason: str = Field(min_length=20, max_length=2000)


class DeliveryProof(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    provider: str = Field(min_length=2, max_length=60)
    evidence_reference: str = Field(min_length=3, max_length=128)
    delivered_at: datetime


class DeliveryAuthority(Protocol):
    def verify(self, db, case, arrangement, proof: DeliveryProof) -> bool: ...


def events(db, case_id):
    return list(
        db.scalars(
            select(Event).where(Event.case_id == case_id).order_by(Event.sequence)
        )
    )


def binding(case, event):
    return f"v1:return:{case.store_id}:{case.buyer_id}:{case.order_id}:{case.id}:{event.id}:{event.kind}:{event.actor_id}"


def context(db, case, now):
    view = disputes.view(db, case, now=now, messages=False)
    return view, return_readiness.project(view)


def version(db, case, readiness, rows, now):
    return uuid5(
        NAMESPACE,
        ledger.digest(
            {
                "case": str(human_decisions.version(db, case)),
                "readiness": readiness["version"],
                "return_window_elapsed": any(
                    e.kind == "delivery_verified" and now >= e.due_at for e in rows
                ),
                "events": [str(e.id) for e in rows],
            }
        ),
    )


def source_key(view):
    return (
        view["human_decision"]["id"]
        if view["human_decision"]
        else view["resolution"]["id"]
    )


def completed(db, case, rows, now):
    from .after_sales_models import ReturnCompletion

    result = {
        str(r.item_id): (r.evidence_id, r.human_decision_id)
        for r in db.scalars(
            select(ReturnCompletion).where(ReturnCompletion.case_id == case.id)
        )
    }
    human = human_decisions.summary(db, case, now=now)
    human_row = human_decisions.latest(db, case.id)
    approved = bool(
        human
        and human["state"] == "decision_ready"
        and human.get("return_resolution") == "accept_received_return"
    )
    for accepted in [e for e in rows if e.kind == "accepted"]:
        proposal = db.get(Event, accepted.target_id)
        proof = next(
            (
                e
                for e in rows
                if e.kind == "delivery_verified" and e.target_id == accepted.id
            ),
            None,
        )
        reply = next(
            (
                e
                for e in rows
                if e.kind in {"seller_confirmed", "seller_problem"}
                and e.target_id == accepted.id
            ),
            None,
        )
        evidence = (
            reply
            if reply and reply.kind == "seller_confirmed"
            else proof
            if proof and now >= proof.due_at and not reply
            else None
        )
        human_fact = (
            human_row
            if approved
            and str(accepted.id) in human_row.data.get("return_arrangement_ids", [])
            else None
        )
        if evidence or human_fact:
            for item in proposal.data["items"]:
                result.setdefault(
                    item["item_id"],
                    (
                        evidence.id if evidence else None,
                        human_fact.id if not evidence else None,
                    ),
                )
    return result


def materialize(db, case, *, now=None):
    from .after_sales_models import ReturnCompletion
    from .dispute_models import DisputeItem

    now = now or utcnow()
    mapping = completed(db, case, events(db, case.id), now)
    for ident, (evidence, human) in mapping.items():
        if not db.scalar(
            select(ReturnCompletion.id).where(
                ReturnCompletion.case_id == case.id,
                ReturnCompletion.item_id == UUID(ident),
            )
        ):
            claim = db.get(DisputeItem, (case.id, UUID(ident)))
            db.add(
                ReturnCompletion(
                    case_id=case.id,
                    item_id=UUID(ident),
                    quantity=claim.quantity,
                    evidence_id=evidence,
                    human_decision_id=human,
                    completed_at=now,
                )
            )
    db.flush()


def summary(db, case, view, *, now=None):
    now = now or utcnow()
    readiness = view.get("return_readiness") or return_readiness.project(view)
    rows = events(db, case.id)
    human = view.get("human_decision")
    required = {i["item_id"]: i for i in readiness["items"] if i["return_required"]}
    done = completed(db, case, rows, now)
    remaining = {k: v for k, v in required.items() if k not in done}
    replace = bool(
        human
        and human["state"] == "decision_ready"
        and human.get("return_resolution") == "replace_arrangements"
    )
    phase = human["id"] if replace else "initial"
    accepted_rows = [
        e
        for e in rows
        if e.kind == "accepted" and e.data.get("phase", "initial") == phase
    ]
    accepted = accepted_rows[-1] if accepted_rows else None
    proposals = [
        e
        for e in rows
        if e.kind == "proposed" and e.data.get("phase", "initial") == phase
    ]
    proposal = (
        db.get(Event, accepted.target_id)
        if accepted
        else proposals[-1]
        if proposals
        else None
    )
    proof = next(
        (
            e
            for e in rows
            if e.kind == "delivery_verified" and accepted and e.target_id == accepted.id
        ),
        None,
    )
    reply = next(
        (
            e
            for e in rows
            if e.kind in {"seller_confirmed", "seller_problem"}
            and accepted
            and e.target_id == accepted.id
        ),
        None,
    )
    ready = readiness["outcome_ready"]
    arranged = (
        {i["item_id"]: i["quantity"] for i in proposal.data["items"]}
        if proposal
        else {}
    )
    required_scope = {k: i["quantity"] for k, i in required.items()}
    matches = bool(
        proposal
        and ready
        and (
            proposal.data["source_id"] == source_key(view)
            or (accepted and required_scope == arranged)
        )
    )
    stale = bool(
        proposal
        and not accepted
        and (
            not matches
            or proposal.data["case_version"] != str(human_decisions.version(db, case))
            or arranged != {k: v["quantity"] for k, v in remaining.items()}
        )
    )
    from .after_sales_models import AfterSaleSettlement

    settled = list(
        db.scalars(
            select(AfterSaleSettlement).where(
                AfterSaleSettlement.source_kind == "dispute",
                AfterSaleSettlement.source_id == case.id,
            )
        )
    )
    cash_done = bool(
        settled
        and any(s.outcome == "refunded" for s in settled)
        and all(
            i["item_id"] in {str(s.item_id) for s in settled} for i in view["items"]
        )
    )
    state = (
        "refund_completed"
        if cash_done
        else "outcome_review_pending"
        if not ready
        else "no_return_required"
        if not required
        else "refund_processing_pending"
        if not remaining
        else "outcome_review_pending"
        if accepted and not matches
        else "arrangements_pending"
        if not proposal
        else "review_terms"
        if not accepted
        else "problem_reported"
        if reply and reply.kind == "seller_problem"
        else "awaiting_seller_confirmation"
        if proof
        else "awaiting_return"
    )
    policy = (
        db.get(CheckoutOrder, case.order_id)
        .snapshot.get("return_policy", {})
        .get("terms", {})
    )
    payer = (
        "buyer"
        if case.reason == "change_of_mind" and policy.get("buyer_pays_return")
        else "seller_or_responsible_provider"
    )
    return {
        "version": str(
            uuid5(
                version(db, case, readiness, rows, now),
                ledger.digest([sorted(done), phase]),
            )
        ),
        "phase": phase,
        "state": state,
        "shipping_payer": payer,
        "proposal": {
            "id": str(proposal.id),
            "instructions": open_text(proposal.ciphertext, binding(case, proposal)),
            "items": proposal.data["items"],
            "shipping_payer": proposal.data.get("shipping_payer", payer),
            "created_at": proposal.occurred_at,
            "stale": stale,
        }
        if proposal
        else None,
        "accepted_at": accepted.occurred_at if accepted else None,
        "return_delivery_verified_at": proof.occurred_at
        if proof
        else reply.occurred_at
        if reply and reply.kind == "seller_confirmed"
        else None,
        "delivered_at": proof.data["delivered_at"] if proof else None,
        "seller_confirmation_due_at": proof.due_at if proof else None,
        "seller_response": {
            "kind": reply.kind,
            "at": reply.occurred_at,
            "reason": open_text(reply.ciphertext, binding(case, reply))
            if reply.ciphertext
            else None,
        }
        if reply
        else None,
        "can_propose": bool(
            ready and remaining and not accepted and len(proposals) < 50
        ),
        "can_accept": bool(
            ready and remaining and proposal and not accepted and not stale
        ),
        "can_confirm": bool(accepted and not reply),
        "can_report_problem": bool(
            accepted and not reply and (not proof or now < proof.due_at)
        ),
        "return_condition_satisfied": bool(ready and required and not remaining),
        "completed_item_ids": sorted(done),
        "refund_completed": cash_done,
        "funds_released": False,
        "stock_restored": False,
    }


def append(
    db,
    case,
    actor,
    client_id,
    hashed,
    kind,
    *,
    now,
    target=None,
    data=None,
    text=None,
    due_at=None,
):
    rows = events(db, case.id)
    latest = max(
        [case.opened_at]
        + [e.occurred_at for e in rows]
        + list(
            db.scalars(
                select(disputes.DisputeEntry.occurred_at).where(
                    disputes.DisputeEntry.case_id == case.id
                )
            )
        )
        + list(
            db.scalars(
                select(human_decisions.Event.occurred_at).where(
                    human_decisions.Event.case_id == case.id
                )
            )
        )
    )
    if now.tzinfo is None or now < latest:
        reject("Return activity cannot precede recorded case history")
    row = Event(
        id=uuid4(),
        case_id=case.id,
        actor_id=actor.id if actor else None,
        client_id=client_id,
        fingerprint=hashed,
        sequence=len(rows) + 1,
        kind=kind,
        target_id=target,
        data=data or {},
        occurred_at=now,
        due_at=due_at,
    )
    if text:
        row.ciphertext = seal(text, binding(case, row))
    db.add(row)
    db.flush()
    return row


@observed("return.action")
def execute(db, user, order_id, case_id, kind, command, *, proposal_id=None, now=None):
    now = now or utcnow()
    _, case = disputes.access(db, user, order_id, case_id, lock=True)
    seller = db.get(Store, case.store_id).owner_id == user.id
    if seller != (kind != "accepted"):
        reject(
            "Only the buyer can accept return instructions"
            if kind == "accepted"
            else "Only the store owner can record this return action",
            403,
        )
    hashed = ledger.digest(
        {
            "kind": kind,
            "actor": str(user.id),
            "proposal_id": str(proposal_id) if proposal_id else None,
            **command.model_dump(mode="json"),
        }
    )
    old = db.scalar(
        select(Event).where(
            Event.case_id == case.id, Event.client_id == command.client_id
        )
    )
    view, readiness = context(db, case, now)
    current = summary(db, case, {**view, "return_readiness": readiness}, now=now)
    if old:
        if old.fingerprint != hashed or old.actor_id != user.id:
            reject("This return command changed")
        return current
    if str(command.expected_version) != current["version"]:
        reject("Return details changed. Review the current items and instructions.")
    if kind in ("proposed", "accepted") and not readiness["outcome_ready"]:
        reject("The outcome needs review before this return can proceed")
    rows = events(db, case.id)
    acceptance = next(
        (
            e
            for e in reversed(rows)
            if e.kind == "accepted"
            and e.data.get("phase", "initial") == current["phase"]
        ),
        None,
    )
    target = None
    data = {}
    text = None
    if kind == "proposed":
        if not current["can_propose"] or command.seller_covers_return != (
            current["shipping_payer"] != "buyer"
        ):
            reject(
                "Return arrangements require eligible items and seller-paid return delivery"
            )
        materialize(db, case, now=now)
        text = command.instructions
        data = {
            "phase": current["phase"],
            "source_id": source_key(view),
            "case_version": str(human_decisions.version(db, case)),
            "items": [
                i
                for i in readiness["items"]
                if i["return_required"]
                and i["item_id"] not in current["completed_item_ids"]
            ],
            "shipping_payer": current["shipping_payer"],
        }
    elif kind == "accepted":
        if (
            not command.acknowledged
            or not current["can_accept"]
            or str(proposal_id) != current["proposal"]["id"]
        ):
            reject("Review and explicitly accept the current return instructions")
        target = proposal_id
        data = {"phase": current["phase"]}
    else:
        if (
            not command.acknowledged
            or not current["can_confirm"]
            or (kind == "seller_problem" and not current["can_report_problem"])
        ):
            reject(
                "This return response is unavailable. Review its current state and original deadline."
            )
        target = acceptance.id
        text = command.reason if kind == "seller_problem" else None
    append(
        db,
        case,
        user,
        command.client_id,
        hashed,
        kind,
        now=now,
        target=target,
        data=data,
        text=text,
    )
    materialize(db, case, now=now)
    return summary(db, case, {**view, "return_readiness": readiness}, now=now)


@observed("return.delivery")
def verify_delivery(db, case_id, arrangement_id, proof, *, authority=None, now=None):
    """Internal only. First verified observation starts a full 72-hour window."""
    now = now or utcnow()
    case = db.get(disputes.DisputeCase, case_id)
    authority = authority if authority is not None else DELIVERY_AUTHORITY
    if not case or authority is None:
        reject("Verified return delivery is unavailable", 403)
    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == case.order_id).with_for_update()
    )
    arrangement = db.get(Event, arrangement_id)
    if (
        not arrangement
        or arrangement.case_id != case.id
        or arrangement.kind != "accepted"
        or not authority.verify(db, case, arrangement, proof)
    ):
        reject("Verified return delivery is unavailable", 403)
    hashed = ledger.digest(
        {"arrangement": str(arrangement_id), **proof.model_dump(mode="json")}
    )
    rows = events(db, case.id)
    old = next((e for e in rows if e.client_id == proof.client_id), None)
    if old:
        if old.kind != "delivery_verified" or old.fingerprint != hashed:
            reject("This delivery evidence changed")
        return old
    if any(
        e.kind == "delivery_verified" and e.target_id == arrangement.id for e in rows
    ):
        reject("The original return delivery clock is already recorded")
    if (
        proof.delivered_at.tzinfo is None
        or not arrangement.occurred_at <= proof.delivered_at <= now
    ):
        reject(
            "Return delivery must follow accepted arrangements and cannot be in the future"
        )
    row = append(
        db,
        case,
        None,
        proof.client_id,
        hashed,
        "delivery_verified",
        now=now,
        target=arrangement.id,
        data={
            "provider": proof.provider,
            "evidence_digest": ledger.digest(proof.evidence_reference),
            "delivered_at": proof.delivered_at.isoformat(),
        },
        due_at=now + timedelta(days=3),
    )
    jobs.schedule(
        db,
        "commerce.return.confirmation_due",
        {"order_id": case.order_id, "case_id": case.id, "delivery_id": row.id},
        row.due_at,
    )
    db.flush()
    return row


@observed("return.deadline")
def mature(db, event, *, now=None):
    now = now or utcnow()
    case = db.get(disputes.DisputeCase, UUID(event.refs["case_id"]))
    if not case or str(case.order_id) != event.refs["order_id"]:
        return
    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == case.order_id).with_for_update()
    )
    proof = db.get(Event, UUID(event.refs["delivery_id"]))
    if (
        not proof
        or proof.case_id != case.id
        or proof.kind != "delivery_verified"
        or now < proof.due_at
    ):
        raise ValueError("Return confirmation deadline is not due")
    rows = events(db, case.id)
    if any(
        (
            e.kind in ("seller_confirmed", "seller_problem")
            and e.target_id == proof.target_id
        )
        or (e.kind == "window_elapsed" and e.target_id == proof.id)
        for e in rows
    ):
        return
    key = uuid5(proof.id, "return-window-elapsed")
    append(
        db,
        case,
        None,
        key,
        ledger.digest({"delivery_id": str(proof.id)}),
        "window_elapsed",
        now=now,
        target=proof.id,
    )

    materialize(db, case, now=now)
