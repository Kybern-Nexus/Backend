"""Case-scoped staff authority; every decision rechecks MFA and assignment."""

from sqlalchemy import func, select, text

from api.modules.admin.models import AdminSession as BrowserSession
from api.modules.commerce import disputes, human_decisions
from api.modules.commerce.dispute_models import DisputeCase
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User

from . import access
from .models import StaffAssignment


class Authority:
    def __init__(self, session_id):
        self.session_id = session_id

    def authorize(self, db, actor, case, action):
        permission = {
            "read": "cases.read",
            "decide": "cases.decide",
            "review": "cases.review",
        }.get(action)
        grant = access.require(
            db, actor, db.get(BrowserSession, self.session_id), permission, case=case
        )
        access.audit(
            db,
            grant,
            "case_access",
            "staff:" + str(actor.id),
            {"case_id": str(case.id), "action": action},
        )
        return True


def listing(db, user, session, *, page=1, query=""):
    from sqlalchemy import or_

    grant = access.require(db, user, session, "cases.read")
    scope = (
        StaffAssignment.user_id == user.id,
        StaffAssignment.revoked_at.is_(None),
        DisputeCase.buyer_id != access.marketplace_actor_id(user),
        Store.owner_id != access.marketplace_actor_id(user),
    )
    base = (
        select(DisputeCase, Store.store_name, User.first_name, User.last_name)
        .join(StaffAssignment, StaffAssignment.case_id == DisputeCase.id)
        .join(Store, Store.id == DisputeCase.store_id)
        .join(User, User.id == DisputeCase.buyer_id)
        .where(*scope)
    )
    if query.strip():
        pattern = (
            "%"
            + query.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            + "%"
        )
        base = base.where(
            or_(
                DisputeCase.reference.ilike(pattern),
                Store.store_name.ilike(pattern),
                User.first_name.ilike(pattern),
                User.last_name.ilike(pattern),
            )
        )
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(
        base.order_by(DisputeCase.opened_at, DisputeCase.id)
        .offset((page - 1) * 20)
        .limit(20)
    ).all()
    access.audit(
        db,
        grant,
        "queue_read",
        "staff:" + str(user.id),
        {"case_ids": [str(r[0].id) for r in rows]},
    )
    return {
        "total": total,
        "page": page,
        "size": 20,
        "items": [
            {
                "id": str(case.id),
                "reference": case.reference,
                "store_name": store,
                "buyer_name": f"{first} {last}".strip() or "Customer",
                "opened_at": case.opened_at,
                "escalation_due_at": case.escalation_due_at,
            }
            for case, store, first, last in rows
        ],
    }


def read(db, user, session, case_id, *, page=1):
    case = human_decisions.locked_staff(
        db, user, case_id, "read", Authority(session.id)
    )
    result = disputes.view(db, case, page=page)
    result["requires_return_resolution"] = human_decisions.return_revision_available(
        db, case
    )
    result["case_version"] = context_version(db, case)
    return result


def context_version(db, case):
    from uuid import uuid5

    from api.modules.commerce.ledger import digest
    from api.modules.commerce.return_models import ReturnEvent

    returns = [
        str(x)
        for x in db.scalars(
            select(ReturnEvent.id)
            .where(ReturnEvent.case_id == case.id)
            .order_by(ReturnEvent.sequence)
        )
    ]
    return str(
        uuid5(case.id, digest([str(human_decisions.version(db, case)), returns]))
    )


def execute(db, user, session, case_id, body, *, review_id=None):
    from fastapi import HTTPException

    from api.infrastructure.jobs.models import utcnow
    from api.modules.commerce.ledger import digest

    from .models import StaffCommand

    kind = "review" if review_id else "decision"
    authority = Authority(session.id)
    case = human_decisions.locked_staff(
        db, user, case_id, "review" if review_id else "decide", authority
    )
    fingerprint = digest(
        {
            "kind": kind,
            "target": str(review_id) if review_id else None,
            "body": body.model_dump(mode="json"),
        }
    )
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "staff-command:" + str(body.client_id)},
    )
    previous = db.get(StaffCommand, body.client_id)
    if previous:
        if (
            previous.case_id != case.id
            or previous.actor_id != user.id
            or previous.kind != kind
            or previous.fingerprint != fingerprint
        ):
            raise HTTPException(409, "Staff command identity changed")
        core_version = previous.core_version
    else:
        if str(body.expected_version) != context_version(db, case):
            raise HTTPException(409, "Case evidence changed; refresh and confirm again")
        core_version = human_decisions.version(db, case)
        db.add(
            StaffCommand(
                client_id=body.client_id,
                case_id=case.id,
                actor_id=user.id,
                kind=kind,
                fingerprint=fingerprint,
                core_version=core_version,
                created_at=utcnow(),
            )
        )
        db.flush()
    command = body.model_copy(update={"expected_version": core_version})
    return (
        human_decisions.review(db, user, case_id, review_id, command, authority)
        if review_id
        else human_decisions.decide(db, user, case_id, command, authority)
    )
