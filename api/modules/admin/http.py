"""MFA-gated Admin Finance & Recovery API endpoints."""

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, cast, func, or_, select, update
from sqlalchemy.orm import Session

from api.infrastructure.identity.models import BrowserSession
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.admin.auth import (
    PRIVATE,
)
from api.modules.admin.auth import (
    check_admin_csrf as check_csrf,
)
from api.modules.admin.auth import (
    current_admin as current_user,
)
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce.benefit_models import MerchantActivation, WaitlistEntry
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.commerce.execution_models import PayoutDispatch
from api.modules.commerce.ledger_models import LedgerEntry, LedgerItem
from api.modules.commerce.orchestration_models import (
    FinanceCase,
    FinanceCaseEvent,
    ReleaseIntent,
)
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payout_models import PayoutAllocation, PayoutRequest
from api.modules.commerce.promotion_models import PromotionSettings
from api.modules.dialogue.models import Invocation, Turn
from api.modules.engagement.review_models import Review
from api.modules.pricepal.comparison_models import CatalogEquivalenceReview
from api.modules.shipping import (
    booking as shipping_booking,
)
from api.modules.shipping import (
    cancellation as shipping_cancellation,
)
from api.modules.shipping import (
    service as shipping_service,
)
from api.modules.shipping.models import ShippingBooking
from api.modules.support import access
from api.modules.support.models import (
    StaffAssignment,
    StaffAudit,
    StaffElevation,
    StaffGrant,
    StaffWork,
)
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context

from . import commands

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])


class ResolveCaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class ResumeLookupBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_revision: int | None = Field(default=None, ge=0)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


def _require_admin(
    db: Session,
    request: Request,
    user,
    *permissions: str,
    fresh_mfa: bool = False,
):
    now = utcnow()
    session = request.state.browser_session
    grant = None
    for perm in permissions:
        try:
            grant = access.require(db, user, session, perm, now=now)
            break
        except HTTPException:
            continue
    if grant is None:
        access.reject()
    if fresh_mfa:
        elevation = db.get(StaffElevation, session.id)
        if not elevation or elevation.verified_at < now - timedelta(minutes=5):
            raise HTTPException(
                403,
                "Verify your 6-digit authenticator code again before performing this action",
            )
    return grant


def _no_conflict(db: Session, user, *, store_id=None, order_id=None):
    if store_id is not None:
        store = db.get(Store, store_id)
        if not store or store.owner_id == access.marketplace_actor_id(user):
            access.reject()
    if order_id is not None:
        order = db.get(CheckoutOrder, order_id)
        if not order or order.buyer_id == access.marketplace_actor_id(user):
            access.reject()


@router.get("/finance/ledger/summary")
def ledger_summary(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "finance.read", "finance.operate")
    rows = db.execute(
        select(
            LedgerEntry.account,
            func.coalesce(func.sum(LedgerEntry.amount_minor), 0),
        ).group_by(LedgerEntry.account)
    ).all()
    balances = {account: str(net) for account, net in rows}
    response.headers.update(PRIVATE)
    return {"accounts": balances}


@router.get("/finance/cases")
def list_finance_cases(
    request: Request,
    response: Response,
    state: str | None = Query(None),
    target_kind: str | None = Query(None),
    hold_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    grant = _require_admin(
        db, request, user, "finance.read", "finance.reconcile", "finance.operate"
    )
    stmt = (
        select(FinanceCase, Store.store_name)
        .join(Store, Store.id == FinanceCase.store_id)
        .order_by(FinanceCase.created_at.desc(), FinanceCase.id.desc())
        .limit(limit)
    )
    if state:
        stmt = stmt.where(FinanceCase.state == state)
    if target_kind:
        stmt = stmt.where(FinanceCase.target_kind == target_kind)
    if hold_only:
        stmt = stmt.where(FinanceCase.financial_hold.is_(True))
    if not {"finance.read", "finance.operate"}.intersection(grant.permissions):
        stmt = stmt.join(StaffWork, StaffWork.finance_id == FinanceCase.id).where(
            StaffWork.assigned_id == user.id
        )
    from types import SimpleNamespace

    from api.modules.support.work import conflict

    rows = [
        (case, name)
        for case, name in db.execute(stmt).all()
        if not conflict(
            db, SimpleNamespace(review_id=None, finance_id=case.id), user.id
        )
    ]
    access.audit(
        db, grant, "admin_finance_queue_read", f"staff:{user.id}", {"count": len(rows)}
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(case.id),
                "target_kind": case.target_kind,
                "target_id": str(case.target_id),
                "store_id": str(case.store_id),
                "store_name": store_name,
                "provider": case.provider,
                "reason": case.reason,
                "state": case.state,
                "financial_hold": case.financial_hold,
                "revision": case.revision,
                "created_at": case.created_at,
            }
            for case, store_name in rows
        ]
    }


@router.post("/finance/cases/{case_id}/resolve")
def resolve_finance_case(
    case_id: UUID,
    body: ResolveCaseBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "finance_case_resolved", case_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    case = db.scalar(
        select(FinanceCase)
        .where(FinanceCase.id == case_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not case:
        access.reject()
    from types import SimpleNamespace

    from api.modules.support.work import conflict

    if conflict(db, SimpleNamespace(review_id=None, finance_id=case.id), user.id):
        access.reject()
    if case.financial_hold:
        raise HTTPException(409, "Provider-evidence holds cannot be cleared by staff. Recheck and reconcile the matching provider and ledger evidence first.")
    commands.expected_revision(body, case.revision)
    if case.state != "resolved":
        db.add(
            FinanceCaseEvent(
                case_id=case.id,
                client_id=body.client_id,
                staff_actor_id=user.id,
                action="resolve",
                reason_code="admin_resolved",
                fingerprint=fp,
                occurred_at=utcnow(),
            )
        )
        db.flush()
        case.state = "resolved"
        case.revision += 1
    result = {
        "id": str(case.id),
        "state": case.state,
        "financial_hold": case.financial_hold,
        "revision": case.revision,
    }
    commands.record(db, user, grant, body, "finance_case_resolved", case_id, fp, result)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/finance/releases")
def list_release_intents(
    request: Request,
    response: Response,
    state: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "finance.read", "finance.operate")
    stmt = (
        select(ReleaseIntent, CheckoutOrder.reference, Store.store_name)
        .join(CheckoutOrder, CheckoutOrder.id == ReleaseIntent.order_id)
        .join(Store, Store.id == CheckoutOrder.store_id)
        .order_by(ReleaseIntent.created_at.desc(), ReleaseIntent.id.desc())
        .limit(limit)
    )
    if state:
        stmt = stmt.where(ReleaseIntent.state == state)
    rows = db.execute(stmt).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(intent.id),
                "reference": intent.reference,
                "order_reference": order_ref,
                "store_name": store_name,
                "provider": intent.provider,
                "state": intent.state,
                "reason": intent.reason,
                "amount_minor": str(intent.amount_minor),
                "attempts": intent.attempts,
                "revision": commands.revision(db, intent.id),
                "created_at": intent.created_at,
            }
            for intent, order_ref, store_name in rows
        ]
    }


@router.post("/finance/releases/{intent_id}/resume-lookup")
def resume_release_lookup(
    intent_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "release_lookup_resumed", intent_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    intent = db.scalar(
        select(ReleaseIntent)
        .where(ReleaseIntent.id == intent_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not intent:
        access.reject()
    order = db.get(CheckoutOrder, intent.order_id)
    _no_conflict(
        db, user, store_id=order.store_id if order else None, order_id=intent.order_id
    )
    commands.expected_revision(body, commands.revision(db, intent_id))
    if intent.state not in {"needs_review", "pending"}:
        raise HTTPException(
            409, f"Release intent in state {intent.state} cannot resume lookup"
        )
    if intent.lease_id and intent.lease_until and intent.lease_until > utcnow():
        raise HTTPException(409, "Release lookup is already running")
    if not intent.submitted_at:
        raise HTTPException(
            409,
            "There is no submitted release to verify; this action cannot submit a payment",
        )
    if db.scalar(
        select(FinanceCase.id)
        .where(
            FinanceCase.store_id == order.store_id, FinanceCase.financial_hold.is_(True)
        )
        .limit(1)
    ):
        raise HTTPException(
            409, "Resolve conflicting provider evidence before resuming this release"
        )
    result = {
        "id": str(intent.id),
        "reference": intent.reference,
        "state": "pending",
        "previous_state": intent.state,
        "previous_attempts": intent.attempts,
    }
    commands.record(
        db, user, grant, body, "release_lookup_resumed", intent_id, fp, result
    )
    now = utcnow()
    intent.reason = None
    if intent.recovery_id:
        jobs.cancel_deadline(db, intent.recovery_id)
    intent.recovery_id = None
    intent.state = "pending"
    jobs.enqueue(db, "commerce.release.recover", {"intent_id": intent.id}, now=now)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/finance/payouts")
def list_payouts(
    request: Request,
    response: Response,
    state: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "finance.read", "finance.operate")
    stmt = (
        select(PayoutRequest, Store.store_name)
        .join(Store, Store.id == PayoutRequest.store_id)
        .order_by(PayoutRequest.created_at.desc(), PayoutRequest.id.desc())
        .limit(limit)
    )
    if state:
        stmt = stmt.where(PayoutRequest.state == state)
    rows = db.execute(stmt).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(payout.id),
                "reference": payout.reference,
                "store_id": str(payout.store_id),
                "store_name": store_name,
                "provider": payout.provider,
                "state": payout.state,
                "amount_minor": str(payout.amount_minor),
                "fee_minor": str(payout.fee_minor),
                "bank_net_minor": str(payout.bank_net_minor),
                "revision": commands.revision(db, payout.id),
                "created_at": payout.created_at,
            }
            for payout, store_name in rows
        ]
    }


@router.post("/finance/payouts/{payout_id}/resume-lookup")
def resume_payout_lookup(
    payout_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "payout_lookup_resumed", payout_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    payout = db.scalar(
        select(PayoutRequest)
        .where(PayoutRequest.id == payout_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not payout:
        access.reject()
    _no_conflict(db, user, store_id=payout.store_id)
    if db.scalar(
        select(PayoutAllocation.item_id)
        .join(LedgerItem, LedgerItem.id == PayoutAllocation.item_id)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .where(
            PayoutAllocation.payout_id == payout.id,
            CheckoutOrder.buyer_id == access.marketplace_actor_id(user),
        )
        .limit(1)
    ):
        access.reject()
    if not payout.submitted_at:
        raise HTTPException(409, "There is no submitted payout to verify")
    commands.expected_revision(body, commands.revision(db, payout_id))
    if payout.state not in {"unknown", "needs_review", "pending"}:
        raise HTTPException(409, f"Payout in state {payout.state} cannot resume lookup")
    dispatch = db.get(PayoutDispatch, payout.id)
    if (
        dispatch
        and dispatch.lease_id
        and dispatch.lease_until
        and dispatch.lease_until > utcnow()
    ):
        raise HTTPException(409, "Payout lookup is already running")
    if dispatch:
        if dispatch.recovery_id:
            jobs.cancel_deadline(db, dispatch.recovery_id)
        dispatch.phase = "lookup_required"
        dispatch.recovery_id = None
    jobs.enqueue(db, "commerce.payout.recover", {"payout_id": payout.id}, now=utcnow())
    result = {
        "id": str(payout.id),
        "reference": payout.reference,
        "state": payout.state,
    }
    commands.record(
        db, user, grant, body, "payout_lookup_resumed", payout_id, fp, result
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


class ReasonBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class AcceptingOrdersBody(ReasonBody):
    accepting_orders: bool


def _mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return ""
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def _mask_phone(phone: str | None) -> str:
    if not phone:
        return ""
    return f"••••{phone[-4:]}" if len(phone) >= 4 else "••••"


@router.get("/analytics/overview")
def analytics_overview(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "analytics.read", "finance.read", "orders.read")
    paid_orders, gmv_minor = db.execute(
        select(
            func.count(CheckoutOrder.id),
            func.coalesce(
                func.sum(
                    cast(CheckoutOrder.snapshot["known_total_minor"].astext, BigInteger)
                ),
                0,
            ),
        ).where(CheckoutOrder.status == "paid")
    ).one()
    active_stores = db.scalar(
        select(func.count(Store.id)).where(
            Store.deleted_at.is_(None), Store.store_status == StoreStatus.ACTIVE
        )
    )
    total_buyers = db.scalar(
        select(func.count(User.id)).where(
            User.deleted_at.is_(None), User.role == RoleType.BUYER
        )
    )
    open_finance_holds = db.scalar(
        select(func.count(FinanceCase.id)).where(FinanceCase.financial_hold.is_(True))
    )
    stuck_releases = db.scalar(
        select(func.count(ReleaseIntent.id)).where(
            ReleaseIntent.state == "needs_review"
        )
    )
    stuck_payouts = db.scalar(
        select(func.count(PayoutRequest.id)).where(
            PayoutRequest.state.in_(["unknown", "needs_review"])
        )
    )
    open_disputes = db.scalar(select(func.count(DisputeCase.id)))
    response.headers.update(PRIVATE)
    return {
        "paid_orders": int(paid_orders or 0),
        "gmv_minor": str(gmv_minor or 0),
        "active_stores": int(active_stores or 0),
        "total_buyers": int(total_buyers or 0),
        "attention": {
            "open_finance_holds": int(open_finance_holds or 0),
            "stuck_releases": int(stuck_releases or 0),
            "stuck_payouts": int(stuck_payouts or 0),
            "open_disputes": int(open_disputes or 0),
        },
    }


@router.get("/users")
def list_users(
    request: Request,
    response: Response,
    q: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "users.read", "users.manage")
    stmt = (
        select(User)
        .where(User.deleted_at.is_(None))
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(limit)
    )
    term = q.strip()
    if term:
        stmt = stmt.where(
            or_(
                User.first_name.icontains(term, autoescape=True),
                User.last_name.icontains(term, autoescape=True),
                User.email.icontains(term, autoescape=True),
            )
        )
    rows = list(db.scalars(stmt))
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(u.id),
                "name": f"{u.first_name or ''} {u.last_name or ''}".strip() or "User",
                "email_masked": _mask_email(u.email),
                "phone_masked": _mask_phone(u.phone),
                "role": u.role.value if hasattr(u.role, "value") else str(u.role),
                "is_active": bool(u.is_active),
                "email_verified": bool(u.email_verified),
                "created_at": u.created_at,
            }
            for u in rows
        ]
    }


@router.post("/users/{user_id}/suspend")
def suspend_user(
    user_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "users.manage", fresh_mfa=True)
    if not body.acknowledged or user_id == access.marketplace_actor_id(user):
        access.reject()
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not target:
        access.reject()
    now = utcnow()
    target.is_active = False
    db.execute(
        update(BrowserSession)
        .where(BrowserSession.user_id == target.id, BrowserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    access.audit(
        db,
        grant,
        "user_suspended",
        f"staff:{user.id}",
        {"target_user_id": str(target.id), "reason": body.reason},
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(target.id), "is_active": target.is_active}


@router.post("/users/{user_id}/reactivate")
def reactivate_user(
    user_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "users.manage", fresh_mfa=True)
    if not body.acknowledged:
        access.reject()
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not target:
        access.reject()
    target.is_active = True
    access.audit(
        db,
        grant,
        "user_reactivated",
        f"staff:{user.id}",
        {"target_user_id": str(target.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(target.id), "is_active": target.is_active}


@router.get("/stores")
def list_stores(
    request: Request,
    response: Response,
    q: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "stores.read", "stores.manage")
    stmt = (
        select(Store)
        .where(Store.deleted_at.is_(None))
        .order_by(Store.created_at.desc(), Store.id.desc())
        .limit(limit)
    )
    term = q.strip()
    if term:
        stmt = stmt.where(
            or_(
                Store.store_name.icontains(term, autoescape=True),
                Store.location.icontains(term, autoescape=True),
            )
        )
    rows = list(db.scalars(stmt))
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(s.id),
                "store_name": s.store_name,
                "store_status": s.store_status.value
                if hasattr(s.store_status, "value")
                else str(s.store_status),
                "accepting_orders": bool(s.accepting_orders),
                "location": s.location,
                "created_at": s.created_at,
            }
            for s in rows
        ]
    }


@router.post("/stores/{store_id}/suspend")
def suspend_store(
    store_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "stores.manage", fresh_mfa=True)
    if not body.acknowledged:
        access.reject()
    _no_conflict(db, user, store_id=store_id)
    store = db.scalar(select(Store).where(Store.id == store_id).with_for_update())
    if not store:
        access.reject()
    store.store_status = StoreStatus.SUSPENDED
    access.audit(
        db,
        grant,
        "store_suspended",
        f"staff:{user.id}",
        {"store_id": str(store.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(store.id), "store_status": store.store_status.value}


@router.post("/stores/{store_id}/unsuspend")
def unsuspend_store(
    store_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "stores.manage", fresh_mfa=True)
    if not body.acknowledged:
        access.reject()
    _no_conflict(db, user, store_id=store_id)
    store = db.scalar(select(Store).where(Store.id == store_id).with_for_update())
    if not store:
        access.reject()
    store.store_status = StoreStatus.ACTIVE
    access.audit(
        db,
        grant,
        "store_unsuspended",
        f"staff:{user.id}",
        {"store_id": str(store.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(store.id), "store_status": store.store_status.value}


@router.patch("/stores/{store_id}/accepting-orders")
def set_store_accepting_orders(
    store_id: UUID,
    body: AcceptingOrdersBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "stores.manage", fresh_mfa=True)
    if not body.acknowledged:
        access.reject()
    _no_conflict(db, user, store_id=store_id)
    store = db.scalar(select(Store).where(Store.id == store_id).with_for_update())
    if not store:
        access.reject()
    store.accepting_orders = body.accepting_orders
    access.audit(
        db,
        grant,
        "store_accepting_orders_changed",
        f"staff:{user.id}",
        {
            "store_id": str(store.id),
            "accepting_orders": body.accepting_orders,
            "reason": body.reason,
        },
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(store.id), "accepting_orders": bool(store.accepting_orders)}


@router.get("/orders")
def list_orders(
    request: Request,
    response: Response,
    q: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "orders.read")
    stmt = (
        select(CheckoutOrder, Store.store_name)
        .join(Store, Store.id == CheckoutOrder.store_id)
        .order_by(CheckoutOrder.created_at.desc(), CheckoutOrder.id.desc())
        .limit(limit)
    )
    term = q.strip()
    if term:
        stmt = stmt.where(
            or_(
                CheckoutOrder.reference.icontains(term, autoescape=True),
                Store.store_name.icontains(term, autoescape=True),
            )
        )
    rows = db.execute(stmt).all()
    local_info: dict = {}
    order_ids = [o.id for o, _ in rows]
    if order_ids:
        from api.modules.shipping import local_partners

        for b in db.scalars(
            select(ShippingBooking).where(ShippingBooking.order_id.in_(order_ids))
        ):
            if not local_partners.is_local_dispatch_booking(b):
                continue
            link = local_partners.active_rider_link(db, b.id)
            code = (link.partner_code if link else None) or local_partners.DEFAULT_PARTNER_CODE
            partner = local_partners.get_partner(db, code)
            local_info[b.order_id] = {
                "booking_id": str(b.id),
                "partner_code": code,
                "partner_name": partner.display_name if partner else "Local dispatch",
                "rider_status": link.rider_status if link else "awaiting_pickup",
            }
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(o.id),
                "reference": o.reference,
                "status": o.status,
                "store_name": store_name,
                "known_total_minor": (
                    str(o.snapshot["known_total_minor"])
                    if o.snapshot.get("known_total_minor") is not None
                    else None
                ),
                "method": (o.snapshot.get("fulfilment") or {}).get("method"),
                "created_at": o.created_at,
                "booking_id": (local_info.get(o.id) or {}).get("booking_id"),
                "is_local_dispatch": o.id in local_info,
                "local_dispatch": local_info.get(o.id),
            }
            for o, store_name in rows
        ]
    }


class InviteStaffBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=5, max_length=255)
    first_name: str = Field(default="Admin", min_length=1, max_length=100)
    last_name: str = Field(default="Staff", min_length=1, max_length=100)
    password: str | None = Field(default=None, min_length=10, max_length=256)
    permissions: list[str] = Field(min_length=1, max_length=25)
    acknowledged: bool


@router.get("/staff")
def list_staff(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "staff.read", "staff.manage")
    rows = db.execute(
        select(StaffGrant, AdminUser)
        .join(AdminUser, AdminUser.id == StaffGrant.user_id)
        .order_by(StaffGrant.created_at.desc())
    ).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "user_id": str(grant.user_id),
                "name": f"{u.first_name or ''} {u.last_name or ''}".strip() or "Staff",
                "email_masked": _mask_email(u.email),
                "state": grant.state,
                "permissions": grant.permissions,
                "version": grant.version,
                "created_at": grant.created_at,
            }
            for grant, u in rows
        ]
    }


@router.post("/staff/invite")
def invite_staff(
    body: InviteStaffBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    operator = _require_admin(db, request, user, "staff.manage", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    target = db.scalar(
        select(AdminUser).where(func.lower(AdminUser.email) == body.email.lower())
    )
    if not target:
        if not body.password:
            raise HTTPException(
                422, "Set an initial password for the new admin account"
            )
        platform = db.scalar(
            select(User.id).where(func.lower(User.email) == body.email.lower())
        )
        target = AdminUser(
            email=body.email.lower(),
            first_name=body.first_name,
            last_name=body.last_name,
            password_hash=pwd_context.hash(body.password),
            role="Staff",
            is_active=True,
            created_at=utcnow(),
            updated_at=utcnow(),
            marketplace_user_id=platform,
        )
        db.add(target)
        db.flush()
    if target.id == user.id or not set(body.permissions) <= set(operator.permissions):
        access.reject()
    grant = access.invite(db, target.id, body.permissions, f"staff:{user.id}")
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "user_id": str(grant.user_id),
        "state": grant.state,
        "permissions": grant.permissions,
        "version": grant.version,
    }


@router.post("/staff/{user_id}/revoke")
def revoke_staff(
    user_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    _require_admin(db, request, user, "staff.manage", fresh_mfa=True)
    if not body.acknowledged or user_id == user.id:
        access.reject()
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    if not grant:
        access.reject()
    now = utcnow()
    grant.state = "revoked"
    grant.version += 1
    db.execute(
        update(AdminSession)
        .where(AdminSession.admin_user_id == user_id, AdminSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    access.audit(
        db,
        grant,
        "revoked",
        f"staff:{user.id}",
        {"reason": body.reason},
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "user_id": str(grant.user_id),
        "state": grant.state,
        "version": grant.version,
    }


@router.get("/audit")
def list_audit(
    request: Request,
    response: Response,
    limit: int = Query(100, ge=1, le=500),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "audit.read")
    rows = list(
        db.scalars(
            select(StaffAudit)
            .order_by(StaffAudit.occurred_at.desc(), StaffAudit.id.desc())
            .limit(limit)
        )
    )
    actor_ids = set()
    for event in rows:
        try:
            actor_ids.add(UUID(event.operator_ref.removeprefix("staff:")))
        except ValueError:
            pass
    names = {
        u.id: f"{u.first_name} {u.last_name}".strip()
        for u in db.scalars(select(AdminUser).where(AdminUser.id.in_(actor_ids)))
    }

    def actor_name(event):
        try:
            return names.get(
                UUID(event.operator_ref.removeprefix("staff:")), "Staff operator"
            )
        except ValueError:
            return "System operator"

    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(a.id),
                "user_id": str(a.user_id),
                "event": a.event,
                "operator_ref": a.operator_ref,
                "actor_name": actor_name(a),
                "facts": a.facts,
                "occurred_at": a.occurred_at,
            }
            for a in rows
        ]
    }


class AssignDisputeBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    staff_user_id: UUID
    acknowledged: bool


@router.get("/disputes")
def list_disputes(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    grant = _require_admin(db, request, user, "cases.triage", "cases.read")
    stmt = (
        select(DisputeCase, CheckoutOrder.reference, Store.store_name)
        .join(CheckoutOrder, CheckoutOrder.id == DisputeCase.order_id)
        .join(Store, Store.id == DisputeCase.store_id)
        .order_by(DisputeCase.opened_at.desc(), DisputeCase.id.desc())
        .limit(limit)
    )
    stmt = stmt.where(
        DisputeCase.buyer_id != access.marketplace_actor_id(user),
        Store.owner_id != access.marketplace_actor_id(user),
    )
    if "cases.triage" not in grant.permissions:
        stmt = stmt.join(
            StaffAssignment, StaffAssignment.case_id == DisputeCase.id
        ).where(
            StaffAssignment.user_id == user.id, StaffAssignment.revoked_at.is_(None)
        )
    rows = db.execute(stmt).all()
    access.audit(
        db, grant, "admin_dispute_queue_read", f"staff:{user.id}", {"count": len(rows)}
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(d.id),
                "reference": d.reference,
                "order_reference": order_ref,
                "store_name": store_name,
                "reason": d.reason,
                "financial_review_required": d.financial_review_required,
                "opened_at": d.opened_at,
                "escalation_due_at": d.escalation_due_at,
            }
            for d, order_ref, store_name in rows
        ]
    }


@router.post("/disputes/{case_id}/assign")
def assign_dispute(
    case_id: UUID,
    body: AssignDisputeBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "cases.triage", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    case = db.get(DisputeCase, case_id)
    if not case:
        access.reject()
    store = db.get(Store, case.store_id)
    staff_grant = db.get(StaffGrant, body.staff_user_id)
    if (
        not staff_grant
        or staff_grant.state != "active"
        or not store
        or access.marketplace_actor_id(db.get(AdminUser, body.staff_user_id))
        in (case.buyer_id, store.owner_id)
    ):
        access.reject()
    now = utcnow()
    existing = db.get(StaffAssignment, (body.staff_user_id, case.id))
    if existing:
        existing.revoked_at = None
        existing.assigned_at = now
    else:
        db.add(
            StaffAssignment(
                user_id=body.staff_user_id,
                case_id=case.id,
                assigned_at=now,
            )
        )
    access.audit(
        db,
        grant,
        "dispute_assigned",
        f"staff:{user.id}",
        {"case_id": str(case.id), "assignee": str(body.staff_user_id)},
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"case_id": str(case.id), "staff_user_id": str(body.staff_user_id)}


@router.get("/catalog/products")
def list_catalog_products(
    request: Request,
    response: Response,
    q: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "catalog.read", "catalog.manage")
    stmt = (
        select(CatalogProduct, Store.store_name)
        .join(Store, Store.id == CatalogProduct.store_id)
        .order_by(CatalogProduct.created_at.desc(), CatalogProduct.id.desc())
        .limit(limit)
    )
    term = q.strip()
    if term:
        stmt = stmt.where(
            or_(
                CatalogProduct.name.icontains(term, autoescape=True),
                Store.store_name.icontains(term, autoescape=True),
            )
        )
    rows = db.execute(stmt).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(p.id),
                "name": p.name,
                "category": p.category,
                "store_name": store_name,
                "state": p.state,
                "asking_price_minor": str(p.asking_price_minor),
                "created_at": p.created_at,
            }
            for p, store_name in rows
        ]
    }


@router.post("/catalog/products/{product_id}/archive")
def archive_catalog_product(
    product_id: UUID,
    body: ReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "catalog.manage", fresh_mfa=True)
    if not body.acknowledged:
        access.reject()
    product = db.scalar(
        select(CatalogProduct).where(CatalogProduct.id == product_id).with_for_update()
    )
    if not product:
        access.reject()
    _no_conflict(db, user, store_id=product.store_id)
    product.state = "archived"
    product.version += 1
    access.audit(
        db,
        grant,
        "product_archived",
        f"staff:{user.id}",
        {"product_id": str(product.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(product.id), "state": product.state}


@router.get("/reviews")
def list_reviews(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    grant = _require_admin(db, request, user, "reviews.triage", "reviews.moderate")
    stmt = (
        select(Review, Store.store_name)
        .join(Store, Store.id == Review.store_id)
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(limit)
    )
    stmt = stmt.where(
        Review.buyer_id != access.marketplace_actor_id(user),
        Store.owner_id != access.marketplace_actor_id(user),
    )
    if "reviews.triage" not in grant.permissions:
        stmt = stmt.join(StaffWork, StaffWork.review_id == Review.id).where(
            StaffWork.assigned_id == user.id
        )
    rows = db.execute(stmt).all()
    access.audit(
        db, grant, "admin_review_queue_read", f"staff:{user.id}", {"count": len(rows)}
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(r.id),
                "store_name": store_name,
                "target_kind": r.target_kind,
                "rating": r.rating,
                "body": r.body[:200],
                "created_at": r.created_at,
            }
            for r, store_name in rows
        ]
    }


@router.get("/shipping/exceptions")
def list_shipping_exceptions(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "shipping.operate", "orders.read")
    rows = db.execute(
        select(ShippingBooking, Store.store_name)
        .join(Store, Store.id == ShippingBooking.store_id)
        .where(ShippingBooking.state.in_(["review", "unknown", "rejected"]))
        .order_by(ShippingBooking.created_at.desc())
        .limit(limit)
    ).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "id": str(b.id),
                "store_name": store_name,
                "state": b.state,
                "provider_id": b.provider_id,
                "order_id": str(b.order_id) if b.order_id else None,
                "created_at": b.created_at,
            }
            for b, store_name in rows
        ]
    }


@router.get("/catalog/categories")
def list_catalog_categories(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "catalog.read", "catalog.manage")
    rows = db.execute(
        select(
            CatalogProduct.category,
            func.count(CatalogProduct.id).label("total"),
            func.count(CatalogProduct.id)
            .filter(CatalogProduct.state == "published")
            .label("published"),
        )
        .group_by(CatalogProduct.category)
        .order_by(func.count(CatalogProduct.id).desc())
    ).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "name": category or "Uncategorized",
                "total_products": int(total),
                "published_products": int(published),
            }
            for category, total, published in rows
        ]
    }


@router.post("/catalog/products/{product_id}/restore")
def restore_catalog_product(
    product_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if not body.acknowledged:
        raise HTTPException(400, "Confirmation required")
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "catalog.manage", fresh_mfa=True)
    product = db.scalar(
        select(CatalogProduct).where(CatalogProduct.id == product_id).with_for_update()
    )
    if not product:
        access.reject()
    _no_conflict(db, user, store_id=product.store_id)
    from api.modules.catalog.service import validate_publication

    validate_publication(db, product)
    product.state = "published"
    product.version += 1
    access.audit(
        db,
        grant,
        "product_restored",
        f"staff:{user.id}",
        {"product_id": str(product.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(product.id), "state": product.state}


@router.post("/shipping/bookings/{booking_id}/refresh")
async def refresh_shipping_booking(
    booking_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if not body.acknowledged:
        raise HTTPException(400, "Confirmation required")
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "shipping.operate", fresh_mfa=True)
    row = db.get(ShippingBooking, booking_id)
    if not row:
        raise HTTPException(404, "Shipping booking not found")
    _no_conflict(db, user, store_id=row.store_id, order_id=row.order_id)
    try:
        shipping_service.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Shipping booking is disabled", headers=PRIVATE
        ) from None
    access.audit(
        db,
        grant,
        "shipping_booking_refreshed",
        f"staff:{user.id}",
        {"booking_id": str(row.id), "reason": body.reason},
    )
    db.commit()
    result = await shipping_booking.refresh(
        SessionLocal, row.actor_id, row.id, settings
    )
    response.headers.update(PRIVATE)
    return {"id": str(row.id), "result": result}


@router.post("/shipping/bookings/{booking_id}/cancel")
async def cancel_shipping_booking(
    booking_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if not body.acknowledged:
        raise HTTPException(400, "Confirmation required")
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "shipping.operate", fresh_mfa=True)
    row = db.get(ShippingBooking, booking_id)
    if not row:
        raise HTTPException(404, "Shipping booking not found")
    _no_conflict(db, user, store_id=row.store_id, order_id=row.order_id)
    try:
        shipping_service.configure(settings)
    except ValueError:
        raise HTTPException(
            404, "Shipping booking is disabled", headers=PRIVATE
        ) from None
    access.audit(
        db,
        grant,
        "shipping_booking_cancelled",
        f"staff:{user.id}",
        {"booking_id": str(row.id), "reason": body.reason},
    )
    db.commit()
    outcome = await shipping_cancellation.process(SessionLocal, row.id, settings)
    response.headers.update(PRIVATE)
    return {"id": str(row.id), "outcome": outcome}


@router.get("/ai/overview")
def ai_overview(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "analytics.read", "catalog.read")
    today = utcnow().date()
    today_invocations = int(
        db.scalar(
            select(func.count(Invocation.message_id)).where(Invocation.day == today)
        )
        or 0
    )
    today_reserved_microusd = int(
        db.scalar(
            select(func.coalesce(func.sum(Invocation.reserved_microusd), 0)).where(
                Invocation.day == today
            )
        )
        or 0
    )
    today_unavailable = int(
        db.scalar(
            select(func.count(Invocation.message_id)).where(
                Invocation.day == today,
                Invocation.state == "unavailable",
            )
        )
        or 0
    )
    queued_turns = int(
        db.scalar(select(func.count(Turn.message_id)).where(Turn.state == "queued"))
        or 0
    )
    rules = list(
        db.scalars(
            select(CatalogEquivalenceReview)
            .order_by(CatalogEquivalenceReview.reviewed_at.desc())
            .limit(50)
        )
    )
    response.headers.update(PRIVATE)
    return {
        "today_invocations": today_invocations,
        "today_reserved_microusd": today_reserved_microusd,
        "today_unavailable": today_unavailable,
        "queued_turns": queued_turns,
        "rules": [
            {
                "id": str(r.id),
                "canonical_key": r.canonical_key,
                "condition_key": r.condition_key,
                "delivery_basis_key": r.delivery_basis_key,
                "operator_ref": r.operator_ref,
                "reviewed_at": r.reviewed_at,
                "expires_at": r.expires_at,
                "revoked_at": r.revoked_at,
            }
            for r in rules
        ],
    }


@router.post("/ai/equivalence/{rule_id}/revoke")
def revoke_equivalence_rule(
    rule_id: UUID,
    body: ResumeLookupBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    if not body.acknowledged:
        raise HTTPException(400, "Confirmation required")
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "catalog.manage", fresh_mfa=True)
    rule = db.scalar(
        select(CatalogEquivalenceReview)
        .where(CatalogEquivalenceReview.id == rule_id)
        .with_for_update()
    )
    if not rule:
        raise HTTPException(404, "Equivalence rule not found")
    now = utcnow()
    if rule.revoked_at is None:
        rule.revoked_at = now
    access.audit(
        db,
        grant,
        "equivalence_rule_revoked",
        f"staff:{user.id}",
        {"rule_id": str(rule.id), "reason": body.reason},
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"id": str(rule.id), "revoked_at": rule.revoked_at}


@router.get("/benefits/summary")
def benefits_summary(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "benefits.manage", "stores.read")
    total_waitlist = int(db.scalar(select(func.count(WaitlistEntry.email_digest))) or 0)
    claimed_waitlist = int(
        db.scalar(
            select(func.count(WaitlistEntry.email_digest)).where(
                WaitlistEntry.claimed_by.is_not(None)
            )
        )
        or 0
    )
    merchant_activations = int(
        db.scalar(select(func.count(MerchantActivation.merchant_id))) or 0
    )
    entries = list(
        db.scalars(
            select(WaitlistEntry).order_by(WaitlistEntry.joined_at.desc()).limit(limit)
        )
    )
    response.headers.update(PRIVATE)
    return {
        "total_waitlist": total_waitlist,
        "claimed_waitlist": claimed_waitlist,
        "merchant_activations": merchant_activations,
        "entries": [
            {
                "email_digest_prefix": e.email_digest[:12],
                "source_ref": e.source_ref,
                "joined_at": e.joined_at,
                "claimed": e.claimed_by is not None,
            }
            for e in entries
        ],
    }


@router.get("/promotions")
def list_promotions(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "stores.read", "benefits.manage")
    rows = db.execute(
        select(PromotionSettings, Store.store_name)
        .join(Store, Store.id == PromotionSettings.store_id)
        .order_by(PromotionSettings.revision.desc())
        .limit(limit)
    ).all()
    response.headers.update(PRIVATE)
    return {
        "items": [
            {
                "store_id": str(p.store_id),
                "store_name": store_name,
                "revision": p.revision,
                "config": p.config,
            }
            for p, store_name in rows
        ]
    }


@router.post("/finance/cases/{case_id}/reconcile-release")
async def reconcile_release_case(
    case_id: UUID,
    body: ResolveCaseBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Operator can request a read; only matched provider/ledger evidence clears a hold."""
    from sqlalchemy.orm import sessionmaker
    from api.modules.commerce import release_reconciliation

    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "release_case_reconciled", case_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    case = db.get(FinanceCase, case_id)
    if not case or case.target_kind != "release":
        raise HTTPException(404, "Release review unavailable")
    from types import SimpleNamespace
    from api.modules.support.work import conflict
    if conflict(db, SimpleNamespace(review_id=None, finance_id=case.id), user.id):
        access.reject()
    commands.expected_revision(body, case.revision)
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    db.commit()  # Do not retain request locks across provider I/O.
    result = await release_reconciliation.reconcile(factory, case_id, expected_revision=body.expected_revision)
    old, fp = commands.previous(db, user, body, "release_case_reconciled", case_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    commands.record(db, user, grant, body, "release_case_reconciled", case_id, fp, result)
    db.commit()
    response.headers.update(PRIVATE)
    return result


from .controls_http import router as _controls_router  # noqa: E402

router.include_router(_controls_router)
