"""Assigned moderation and financial review; no provider finality from staff input."""

import secrets
from uuid import uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text

from api.infrastructure.jobs.models import utcnow
from api.modules.admin.models import AdminUser
from api.modules.commerce import finance_cases, ledger
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.orchestration_models import (
    FinanceCase,
    FinanceCaseEvent,
    PayoutStatementAudit,
    ReleaseIntent,
    ReleaseResponse,
)
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.payout_models import (
    PayoutAllocation,
    PayoutConflict,
    PayoutReceipt,
    PayoutRequest,
)
from api.modules.engagement import moderation
from api.modules.engagement.review_models import (
    Review,
    ReviewComment,
    ReviewModeration,
    ReviewPhoto,
    ReviewReport,
)
from api.v1.app.store.models.store_model import Store

from . import access
from .models import StaffAudit, StaffGrant, StaffWork


def permission(row):
    return "reviews.moderate" if row.review_id else "finance.reconcile"


def conflict(db, row, user_id):
    admin = db.get(AdminUser, user_id)
    if not admin or not admin.is_active or admin.deleted_at:
        return True
    user_id = access.marketplace_actor_id(admin)
    target = (
        db.get(Review, row.review_id)
        if row.review_id
        else db.get(FinanceCase, row.finance_id)
    )
    if not target:
        return True
    store = db.get(Store, target.store_id)
    if not store or store.owner_id == user_id:
        return True
    if row.review_id:
        return target.buyer_id == user_id
    if target.target_kind in {"release", "settlement"}:
        intent = db.get(
            PaymentAttempt if target.target_kind == "settlement" else ReleaseIntent,
            target.target_id,
        )
        order = db.get(CheckoutOrder, intent.order_id) if intent else None
        return not order or order.buyer_id == user_id
    return bool(
        db.scalar(
            select(PayoutAllocation.item_id)
            .join(LedgerItem, LedgerItem.id == PayoutAllocation.item_id)
            .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
            .where(
                PayoutAllocation.payout_id == target.target_id,
                CheckoutOrder.buyer_id == user_id,
            )
            .limit(1)
        )
    )


def ensure_item(db, *, review_id=None, finance_id=None):
    """Idempotently enqueue a StaffWork item the instant a ReviewReport or FinanceCase is persisted."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    if bool(review_id) == bool(finance_id):
        raise ValueError("Provide exactly one of review_id or finance_id")
    values = {
        "id": uuid4(),
        "reference": "SW-" + secrets.token_hex(6).upper(),
        "created_at": utcnow(),
        "revision": 0,
    }
    if review_id is not None:
        values["review_id"] = review_id
        conflict_col = [StaffWork.review_id]
    else:
        values["finance_id"] = finance_id
        conflict_col = [StaffWork.finance_id]
    db.execute(
        pg_insert(StaffWork)
        .values(**values)
        .on_conflict_do_nothing(index_elements=conflict_col)
    )


def sync(db):
    # Trusted operator operation. No unassigned work is exposed through staff APIs.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('support-work-sync',0))")
    )
    targets = [
        ("review_id", ident)
        for ident in db.scalars(select(ReviewReport.review_id).distinct())
    ]
    targets += [("finance_id", ident) for ident in db.scalars(select(FinanceCase.id))]
    for field, ident in targets:
        if not db.scalar(
            select(StaffWork.id).where(getattr(StaffWork, field) == ident)
        ):
            db.add(
                StaffWork(
                    id=uuid4(),
                    reference="SW-" + secrets.token_hex(6).upper(),
                    created_at=utcnow(),
                    revision=0,
                    **{field: ident},
                )
            )
    db.flush()


def assign(db, reference, user_id, operator, *, remove=False):
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    row = db.scalar(
        select(StaffWork).where(StaffWork.reference == reference).with_for_update()
    )
    if (
        not grant
        or grant.state == "revoked"
        or not row
        or permission(row) not in grant.permissions
        or conflict(db, row, user_id)
    ):
        access.reject()
    previous = row.assigned_id
    if remove and previous != user_id:
        access.reject()
    row.assigned_id = None if remove else user_id
    row.revision += 1
    access.audit(
        db,
        grant,
        "work_unassigned" if remove else "work_assigned",
        operator,
        {
            "reference": row.reference,
            "previous_staff": str(previous) if previous else None,
        },
    )
    return row


def guard(db, user, session, ident):
    stub = db.get(StaffWork, ident)
    if not stub:
        access.reject()
    grant = access.require(db, user, session, permission(stub))
    row = db.scalar(
        select(StaffWork)
        .where(StaffWork.id == ident)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row.assigned_id != user.id or conflict(db, row, user.id):
        access.reject()
    access.audit(
        db, grant, "work_access", "staff:" + str(user.id), {"reference": row.reference}
    )
    return row


def listing(db, user, session, page=1):
    grant = access.member(db, user, session)
    access.require(db, user, session, grant.permissions[0])
    allowed = []
    if "reviews.moderate" in grant.permissions:
        allowed.append(StaffWork.review_id.is_not(None))
    if "finance.reconcile" in grant.permissions:
        allowed.append(StaffWork.finance_id.is_not(None))
    if not allowed:
        return {"total": 0, "page": page, "items": []}
    owned_release = (
        select(ReleaseIntent.id)
        .join(CheckoutOrder, CheckoutOrder.id == ReleaseIntent.order_id)
        .where(
            ReleaseIntent.id == FinanceCase.target_id,
            CheckoutOrder.buyer_id == access.marketplace_actor_id(user),
        )
        .correlate(FinanceCase)
        .exists()
    )
    owned_payout = (
        select(PayoutAllocation.item_id)
        .join(LedgerItem, LedgerItem.id == PayoutAllocation.item_id)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .where(
            PayoutAllocation.payout_id == FinanceCase.target_id,
            CheckoutOrder.buyer_id == access.marketplace_actor_id(user),
        )
        .correlate(FinanceCase)
        .exists()
    )
    owned_settlement = (
        select(PaymentAttempt.id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(
            PaymentAttempt.id == FinanceCase.target_id,
            CheckoutOrder.buyer_id == access.marketplace_actor_id(user),
        )
        .correlate(FinanceCase)
        .exists()
    )
    base = (
        select(StaffWork, Store.store_name)
        .outerjoin(Review, Review.id == StaffWork.review_id)
        .outerjoin(FinanceCase, FinanceCase.id == StaffWork.finance_id)
        .join(Store, Store.id == func.coalesce(Review.store_id, FinanceCase.store_id))
        .where(
            StaffWork.assigned_id == user.id,
            or_(*allowed),
            Store.owner_id != access.marketplace_actor_id(user),
            or_(
                Review.id.is_(None),
                Review.buyer_id != access.marketplace_actor_id(user),
            ),
            ~owned_release,
            ~owned_settlement,
            ~owned_payout,
        )
    )
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(
        base.order_by(StaffWork.created_at, StaffWork.id)
        .offset((page - 1) * 20)
        .limit(20)
    )
    return {
        "total": total,
        "page": page,
        "items": [
            {
                "id": str(r.id),
                "reference": r.reference,
                "kind": "moderation" if r.review_id else "financial review",
                "store_name": name,
            }
            for r, name in rows
        ],
    }


def version(db, row):
    comments = db.scalar(
        select(func.count())
        .select_from(ReviewComment)
        .where(ReviewComment.review_id == row.review_id)
    )
    sequence = db.scalar(
        select(func.coalesce(func.max(ReviewModeration.sequence), 0)).where(
            ReviewModeration.review_id == row.review_id
        )
    )
    reports = db.scalar(
        select(func.count())
        .select_from(ReviewReport)
        .where(ReviewReport.review_id == row.review_id)
    )
    return str(
        uuid5(row.id, ledger.digest([row.revision, comments, sequence, reports]))
    )


def read(db, user, session, ident, *, comments_page=1):
    row = guard(db, user, session, ident)
    result = {
        "id": str(row.id),
        "reference": row.reference,
        "kind": "moderation" if row.review_id else "financial review",
    }
    if row.review_id:
        review = db.get(Review, row.review_id)
        comments = db.scalars(
            select(ReviewComment)
            .where(ReviewComment.review_id == review.id)
            .order_by(ReviewComment.created_at, ReviewComment.id)
            .offset((comments_page - 1) * 20)
            .limit(21)
        ).all()
        history = db.scalars(
            select(ReviewModeration)
            .where(ReviewModeration.review_id == review.id)
            .order_by(ReviewModeration.sequence)
        ).all()
        result.update(
            version=version(db, row),
            rating=review.rating,
            comments_page=comments_page,
            has_more_comments=len(comments) > 20,
            body=review.body,
            reports=list(
                db.scalars(
                    select(ReviewReport.reason).where(
                        ReviewReport.review_id == review.id
                    )
                )
            ),
            comments=[
                {
                    "id": str(c.id),
                    "body": c.body,
                    "role": c.role,
                    "photos": [
                        str(p)
                        for p in db.scalars(
                            select(ReviewPhoto.id).where(ReviewPhoto.comment_id == c.id)
                        )
                    ],
                }
                for c in comments[:20]
            ],
            history=[
                {
                    "action": r.action,
                    "reason": r.reason,
                    "comment_id": str(r.comment_id) if r.comment_id else None,
                    "at": r.created_at,
                }
                for r in history
            ],
        )
    else:
        case = db.get(FinanceCase, row.finance_id)
        target = db.get(
            PaymentAttempt
            if case.target_kind == "settlement"
            else ReleaseIntent
            if case.target_kind == "release"
            else PayoutRequest,
            case.target_id,
        )
        evidence = []
        models = (
            [("provider_response", ReleaseResponse, "intent_id")]
            if case.target_kind == "release"
            else [
                ("provider_response", PayoutReceipt, "payout_id"),
                ("provider_conflict", PayoutConflict, "payout_id"),
            ]
        )
        if case.target_kind == "settlement":
            models = []
            evidence = [
                {
                    "id": str(e.evidence_id),
                    "kind": e.evidence_kind,
                    "label": (
                        "Provider settlement monitoring · "
                        if e.evidence_kind == "payluk_poll"
                        else "Verified provider settlement · "
                    )
                    + str(e.occurred_at)[:19],
                }
                for e in db.scalars(
                    select(FinanceCaseEvent)
                    .where(
                        FinanceCaseEvent.case_id == case.id,
                        FinanceCaseEvent.action == "provider_observed",
                    )
                    .order_by(FinanceCaseEvent.occurred_at)
                    .limit(100)
                )
            ]
        for kind, model, field in models:
            for e in db.scalars(
                select(model).where(getattr(model, field) == case.target_id)
            ):
                evidence.append(
                    {
                        "id": str(e.id),
                        "kind": kind,
                        "label": kind.replace("_", " ")
                        + " · "
                        + str(
                            getattr(e, "recorded_at", None)
                            or getattr(e, "observed_at", None)
                            or "Recorded evidence"
                        )[:30],
                    }
                )
        if case.target_kind == "payout":
            for e in db.scalars(
                select(PayoutStatementAudit).where(
                    PayoutStatementAudit.provider == case.provider
                )
            ):
                if ledger.digest([case.provider, target.reference]) in e.report.get(
                    "references", []
                ):
                    evidence.append(
                        {
                            "id": str(e.id),
                            "kind": "statement_audit",
                            "label": "Matched statement audit",
                        }
                    )
        if case.target_kind == "settlement":
            result["settlement"] = {
                "checkout_total_minor": target.quote["payable_total_minor"],
                "currency": "NGN",
                "bank_refund_verified": False,
                "refund_amount_minor": None,
            }
        result.update(
            revision=case.revision,
            state=case.state,
            financial_hold=case.financial_hold,
            reason=case.reason,
            provider=case.provider,
            target_reference=(
                db.get(CheckoutOrder, target.order_id).reference
                if case.target_kind == "settlement"
                else target.reference
            ),
            evidence=evidence,
            history=[
                {"action": e.action, "at": e.occurred_at}
                for e in db.scalars(
                    select(FinanceCaseEvent)
                    .where(FinanceCaseEvent.case_id == case.id)
                    .order_by(FinanceCaseEvent.occurred_at, FinanceCaseEvent.id)
                )
            ],
        )
    if row.review_id:
        for event in db.scalars(
            select(StaffAudit)
            .where(
                StaffAudit.event == "moderation_no_action",
                StaffAudit.facts["reference"].astext == row.reference,
            )
            .order_by(StaffAudit.occurred_at)
            .limit(50)
        ):
            result["history"].append(
                {
                    "action": "no_action",
                    "reason": "no_violation",
                    "at": event.occurred_at,
                }
            )
        result["history"].sort(key=lambda x: x["at"])
    return result


def moderate(db, user, session, ident, command):
    row = guard(db, user, session, ident)
    if not row.review_id:
        access.reject()

    class Authority:
        def verify(self, db, decision):
            current = guard(db, user, session, ident)
            return (
                decision.review_id == current.review_id
                and decision.staff_subject == str(user.id)
            )

    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "support-moderation:" + str(command.command_id)},
    )
    if command.comment_id:
        comment = db.get(ReviewComment, command.comment_id)
        if not comment or comment.review_id != row.review_id:
            raise HTTPException(404, "Comment unavailable")
    prior_no_action = db.scalar(
        select(StaffAudit.id).where(
            StaffAudit.event == "moderation_no_action",
            StaffAudit.facts["command_id"].astext == str(command.command_id),
        )
    )
    if prior_no_action and command.action != "no_action":
        raise HTTPException(409, "Review command already used")
    if command.action == "no_action":
        if command.reason != "no_violation":
            raise HTTPException(
                422, "No-action reviews require no-violation assessment"
            )
        prior = db.scalar(
            select(StaffAudit).where(
                StaffAudit.event == "moderation_no_action",
                StaffAudit.facts["command_id"].astext == str(command.command_id),
            )
        )
        fingerprint = ledger.digest(command.model_dump(mode="json"))
        if prior:
            if (
                prior.user_id != user.id
                or prior.facts.get("fingerprint") != fingerprint
                or prior.facts.get("reference") != row.reference
            ):
                raise HTTPException(409, "Review command changed")
            return {"recorded": True, "action": "no_action"}
        if str(command.expected_version) != version(db, row):
            raise HTTPException(
                409, "Review activity changed; refresh and confirm again"
            )
        if db.scalar(
            select(ReviewModeration.id).where(
                ReviewModeration.command_id == command.command_id
            )
        ):
            raise HTTPException(409, "Review command already used")
        grant = access.require(db, user, session, "reviews.moderate")
        access.audit(
            db,
            grant,
            "moderation_no_action",
            "staff:" + str(user.id),
            {
                "reference": row.reference,
                "command_id": str(command.command_id),
                "fingerprint": fingerprint,
            },
        )
        row.revision += 1
        return {"recorded": True, "action": "no_action"}
    if command.reason == "no_violation":
        raise HTTPException(
            422, "Hiding/restoring requires a permitted moderation ground"
        )
    old = db.scalar(
        select(ReviewModeration).where(
            ReviewModeration.command_id == command.command_id
        )
    )
    if not old and str(command.expected_version) != version(db, row):
        raise HTTPException(409, "Review activity changed; refresh and confirm again")
    decision = moderation.Decision(
        command_id=command.command_id,
        review_id=row.review_id,
        comment_id=command.comment_id,
        staff_subject=str(user.id),
        evidence_ref=row.reference,
        action=command.action,
        reason=command.reason,
    )
    result = moderation.apply(db, decision, authority=Authority())
    return {"recorded": True, "action": result.action}


def reconcile(db, user, session, ident, command):
    row = guard(db, user, session, ident)
    if not row.finance_id:
        access.reject()

    class Authority:
        def authorize(self, db, actor, case, action):
            current = guard(db, user, session, ident)
            return actor.id == user.id and case.id == current.finance_id

    result = finance_cases.decide(db, user, row.finance_id, command, Authority())
    return {
        "recorded": True,
        "state": result.state,
        "financial_hold": result.financial_hold,
        "money_moved": False,
    }
