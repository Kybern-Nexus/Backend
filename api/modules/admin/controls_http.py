"""Section 2B human-judgment Admin endpoints: MFA reset, RBAC edit, dispute reassignment,
return delivery verification, abusive media revocation, exhausted financial exceptions,
category taxonomy normalization, platform announcements, and CSV exports."""

from datetime import datetime
import csv
import io
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank
from api.modules.admin.auth import (
    PRIVATE,
    check_admin_csrf as check_csrf,
    current_admin as current_user,
)
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce import returns as commerce_returns
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.commerce.ledger_models import LedgerEntry, LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.media.models import MediaAsset, ProductPhoto
from api.modules.support import access
from api.modules.support.models import (
    StaffAssignment,
    StaffAudit,
    StaffElevation,
    StaffGrant,
)
from api.v1.app.store.models.store_model import Store
from api.v1.database.db import get_db

from . import commands
from .http import _no_conflict, _require_admin

router = APIRouter()


class AdminReasonBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class EditPermissionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    permissions: list[str] = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class ReassignDisputeBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    staff_user_id: UUID | None = None
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class ReturnDeliveredBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    arrangement_id: UUID
    provider: str = Field(min_length=2, max_length=80)
    evidence_reference: str = Field(min_length=3, max_length=200)
    delivered_at: datetime
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class IdempotentFinanceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class NormalizeCategoryBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_category: str = Field(min_length=1, max_length=120)
    target_category: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=300)
    acknowledged: bool


class AnnouncementBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=140)
    body: str = Field(min_length=10, max_length=2000)
    audience: Literal["all", "buyers", "merchants"] = "all"
    acknowledged: bool


class _AdminReturnDeliveryAuthority:
    """Explicit staff-verified return delivery authority gated by cases.decide + fresh MFA."""

    def verify(self, db, case, arrangement, proof):
        return bool(case and arrangement and proof and proof.evidence_reference)


# ---------------------------------------------------------------------------
# 1. Reset Staff MFA
# ---------------------------------------------------------------------------
@router.post("/staff/{user_id}/reset-mfa")
def reset_staff_mfa(
    user_id: UUID,
    body: AdminReasonBody,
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
    if not grant or grant.state == "revoked":
        access.reject()
    now = utcnow()
    grant.secret_ciphertext = None
    grant.pending_ciphertext = None
    grant.pending_until = None
    grant.last_counter = -1
    grant.failures = 0
    grant.locked_until = None
    grant.version += 1
    db.execute(delete(StaffElevation).where(StaffElevation.user_id == user_id))
    db.execute(
        update(AdminSession)
        .where(AdminSession.admin_user_id == user_id, AdminSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    access.audit(
        db,
        grant,
        "mfa_reset",
        f"staff:{user.id}",
        {"reason": body.reason},
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "user_id": str(grant.user_id),
        "mfa_reset": True,
        "version": grant.version,
    }


# ---------------------------------------------------------------------------
# 2. Edit Staff Permissions (subset-only delegation)
# ---------------------------------------------------------------------------
@router.patch("/staff/{user_id}/permissions")
def edit_staff_permissions(
    user_id: UUID,
    body: EditPermissionsBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    operator = _require_admin(db, request, user, "staff.manage", fresh_mfa=True)
    if not body.acknowledged or user_id == user.id:
        access.reject()
    requested = sorted(set(body.permissions))
    if not set(requested) <= set(access.PERMISSIONS) or not set(requested) <= set(
        operator.permissions
    ):
        access.reject()
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    if not grant or grant.state == "revoked":
        access.reject()
    now = utcnow()
    previous = list(grant.permissions or [])
    grant.permissions = requested
    grant.version += 1
    db.execute(delete(StaffElevation).where(StaffElevation.user_id == user_id))
    access.audit(
        db,
        grant,
        "permissions_updated",
        f"staff:{user.id}",
        {"before": previous, "after": requested, "reason": body.reason},
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "user_id": str(grant.user_id),
        "permissions": grant.permissions,
        "version": grant.version,
    }


# ---------------------------------------------------------------------------
# 3. Reassign / Unassign Dispute Case
# ---------------------------------------------------------------------------
@router.post("/disputes/{case_id}/reassign")
def reassign_dispute(
    case_id: UUID,
    body: ReassignDisputeBody,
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
    if not store:
        access.reject()
    now = utcnow()
    if body.staff_user_id is not None:
        target_grant = db.get(StaffGrant, body.staff_user_id)
        target_admin = db.get(AdminUser, body.staff_user_id)
        if (
            not target_grant
            or target_grant.state != "active"
            or not target_admin
            or access.marketplace_actor_id(target_admin)
            in (case.buyer_id, store.owner_id)
        ):
            access.reject()
    # Revoke any current active assignments on this case
    db.execute(
        update(StaffAssignment)
        .where(
            StaffAssignment.case_id == case.id,
            StaffAssignment.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    if body.staff_user_id is not None:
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
        "dispute_reassigned" if body.staff_user_id else "dispute_unassigned",
        f"staff:{user.id}",
        {
            "case_id": str(case.id),
            "assignee": str(body.staff_user_id) if body.staff_user_id else None,
            "reason": body.reason,
        },
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "case_id": str(case.id),
        "staff_user_id": str(body.staff_user_id) if body.staff_user_id else None,
    }


# ---------------------------------------------------------------------------
# 4. Mark Return Physically Delivered (delivery_verified)
# ---------------------------------------------------------------------------
@router.post("/disputes/{case_id}/return-delivered")
def mark_return_delivered(
    case_id: UUID,
    body: ReturnDeliveredBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "cases.decide", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    case = db.get(DisputeCase, case_id)
    if not case:
        access.reject()
    _no_conflict(db, user, store_id=case.store_id, order_id=case.order_id)
    now = utcnow()
    proof = commerce_returns.DeliveryProof(
        client_id=body.client_id,
        provider=body.provider,
        evidence_reference=body.evidence_reference,
        delivered_at=body.delivered_at,
    )
    event = commerce_returns.verify_delivery(
        db,
        case.id,
        body.arrangement_id,
        proof,
        authority=_AdminReturnDeliveryAuthority(),
        now=now,
    )
    access.audit(
        db,
        grant,
        "return_delivery_verified",
        f"staff:{user.id}",
        {
            "case_id": str(case.id),
            "arrangement_id": str(body.arrangement_id),
            "event_id": str(event.id),
            "reason": body.reason,
        },
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "case_id": str(case.id),
        "event_id": str(event.id),
        "due_at": event.due_at,
    }


# ---------------------------------------------------------------------------
# 5. Revoke Abusive MediaAsset
# ---------------------------------------------------------------------------
@router.post("/media/{asset_id}/revoke")
def revoke_media_asset(
    asset_id: UUID,
    body: AdminReasonBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(
        db, request, user, "catalog.manage", "reviews.moderate", fresh_mfa=True
    )
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    asset = db.scalar(
        select(MediaAsset).where(MediaAsset.id == asset_id).with_for_update()
    )
    if not asset:
        raise HTTPException(404, "Media asset unavailable")
    now = utcnow()
    asset.state = "revoked"
    db.execute(delete(ProductPhoto).where(ProductPhoto.asset_id == asset.id))
    access.audit(
        db,
        grant,
        "media_revoked",
        f"staff:{user.id}",
        {
            "asset_id": str(asset.id),
            "store_id": str(asset.store_id),
            "product_id": str(asset.product_id) if asset.product_id else None,
            "reason": body.reason,
        },
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {"asset_id": str(asset.id), "state": asset.state}


# ---------------------------------------------------------------------------
# 6. Exhausted Financial Exception Reviews (Seller Bank + Capture Lookups)
# ---------------------------------------------------------------------------
@router.get("/finance/exceptions")
def list_financial_exceptions(
    request: Request,
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_admin(db, request, user, "finance.read", "finance.operate")
    bank_rows = db.execute(
        select(PaylukSellerBank, Store.store_name)
        .join(Store, Store.id == PaylukSellerBank.store_id)
        .where(PaylukSellerBank.state == "review")
        .order_by(PaylukSellerBank.created_at.desc())
        .limit(limit)
    ).all()
    capture_rows = db.execute(
        select(PaylukCaptureCheckpoint, CheckoutOrder.reference)
        .join(PaymentAttempt, PaymentAttempt.id == PaylukCaptureCheckpoint.attempt_id)
        .join(CheckoutOrder, CheckoutOrder.id == PaymentAttempt.order_id)
        .where(PaylukCaptureCheckpoint.state == "review")
        .order_by(PaylukCaptureCheckpoint.updated_at.desc())
        .limit(limit)
    ).all()
    response.headers.update(PRIVATE)
    return {
        "bank_reviews": [
            {
                "id": str(b.id),
                "store_id": str(b.store_id),
                "store_name": store_name,
                "owner_type": b.owner_type,
                "state": b.state,
                "attempts": b.attempts,
                "reason": b.reason,
                "created_at": b.created_at,
            }
            for b, store_name in bank_rows
        ],
        "capture_reviews": [
            {
                "attempt_id": str(c.attempt_id),
                "order_reference": order_ref,
                "state": c.state,
                "phase": c.phase,
                "attempts": c.attempts,
                "reason": c.reason,
                "updated_at": c.updated_at,
            }
            for c, order_ref in capture_rows
        ],
    }


@router.post("/finance/bank-profiles/{profile_id}/review")
def requeue_seller_bank_review(
    profile_id: UUID,
    body: IdempotentFinanceBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Re-queue an exhausted seller bank review for bounded provider verification."""
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "seller_bank_requeued", profile_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    row = db.scalar(
        select(PaylukSellerBank)
        .where(PaylukSellerBank.id == profile_id)
        .with_for_update()
    )
    if not row:
        raise HTTPException(404, "Seller bank profile unavailable")
    _no_conflict(db, user, store_id=row.store_id)
    if row.state != "review":
        raise HTTPException(409, "Seller bank profile is not awaiting review")
    row.state = "resolving"
    row.attempts = 0
    row.reason = None
    row.claim_id = None
    row.lease_until = None
    result = {"id": str(row.id), "state": row.state, "attempts": row.attempts}
    commands.record(db, user, grant, body, "seller_bank_requeued", row.id, fp, result)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/finance/captures/{attempt_id}/resume-lookup")
def resume_capture_lookup(
    attempt_id: UUID,
    body: IdempotentFinanceBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Re-queue an exhausted capture checkpoint for bounded provider lookup without fabricating finality."""
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "finance.operate", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    old, fp = commands.previous(db, user, body, "capture_lookup_resumed", attempt_id)
    if old:
        response.headers.update(PRIVATE)
        return old.result
    checkpoint = db.scalar(
        select(PaylukCaptureCheckpoint)
        .where(PaylukCaptureCheckpoint.attempt_id == attempt_id)
        .with_for_update()
    )
    if not checkpoint:
        raise HTTPException(404, "Capture checkpoint unavailable")
    attempt = db.get(PaymentAttempt, attempt_id)
    if attempt:
        _no_conflict(db, user, order_id=attempt.order_id)
    if checkpoint.state != "review":
        raise HTTPException(409, "Capture checkpoint is not awaiting manual review")
    now = utcnow()
    checkpoint.state = "pending"
    checkpoint.attempts = 0
    checkpoint.reason = None
    checkpoint.claim_id = None
    checkpoint.lease_until = None
    checkpoint.next_at = now
    checkpoint.updated_at = now
    result = {
        "attempt_id": str(checkpoint.attempt_id),
        "state": checkpoint.state,
        "next_at": checkpoint.next_at.isoformat(),
    }
    commands.record(
        db, user, grant, body, "capture_lookup_resumed", checkpoint.attempt_id, fp, result
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


# ---------------------------------------------------------------------------
# 7. Category Taxonomy Normalization
# ---------------------------------------------------------------------------
@router.post("/catalog/categories/normalize")
def normalize_catalog_category(
    body: NormalizeCategoryBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(db, request, user, "catalog.manage", fresh_mfa=True)
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    now = utcnow()
    result = db.execute(
        update(CatalogProduct)
        .where(
            func.lower(func.trim(CatalogProduct.category))
            == body.source_category.strip().lower()
        )
        .values(
            category=body.target_category.strip(),
            version=CatalogProduct.version + 1,
        )
    )
    updated_count = int(result.rowcount or 0)
    access.audit(
        db,
        grant,
        "category_normalized",
        f"staff:{user.id}",
        {
            "source_category": body.source_category,
            "target_category": body.target_category,
            "updated_count": updated_count,
            "reason": body.reason,
        },
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "source_category": body.source_category,
        "target_category": body.target_category,
        "updated_count": updated_count,
    }


# ---------------------------------------------------------------------------
# 8. Platform Announcements & Audit / Ledger CSV Exports
# ---------------------------------------------------------------------------
@router.post("/announcements")
def publish_platform_announcement(
    body: AnnouncementBody,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    grant = _require_admin(
        db, request, user, "announcements.send", "staff.manage", fresh_mfa=True
    )
    if not body.acknowledged:
        raise HTTPException(422, "Explicit operator confirmation is required")
    now = utcnow()
    event = jobs.enqueue(
        db,
        "platform.announcement",
        {
            "title": body.title,
            "body": body.body,
            "audience": body.audience,
            "published_by": str(user.id),
            "published_at": now.isoformat(),
        },
    )
    access.audit(
        db,
        grant,
        "announcement_published",
        f"staff:{user.id}",
        {
            "event_id": str(event.id),
            "title": body.title,
            "audience": body.audience,
        },
        now=now,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return {
        "event_id": str(event.id),
        "title": body.title,
        "audience": body.audience,
        "published_at": now,
    }


@router.get("/audit/export")
def export_audit_csv(
    request: Request,
    limit: int = Query(1000, ge=1, le=5000),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    grant = _require_admin(db, request, user, "audit.read")
    rows = list(
        db.scalars(
            select(StaffAudit)
            .order_by(StaffAudit.occurred_at.desc(), StaffAudit.id.desc())
            .limit(limit)
        )
    )
    access.audit(
        db,
        grant,
        "audit_csv_exported",
        f"staff:{user.id}",
        {"row_count": len(rows)},
    )
    db.commit()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "user_id", "event", "operator_ref", "occurred_at", "facts"])
    for r in rows:
        writer.writerow(
            [
                str(r.id),
                str(r.user_id),
                r.event,
                r.operator_ref,
                r.occurred_at.isoformat() if r.occurred_at else "",
                json.dumps(r.facts or {}, sort_keys=True),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            **PRIVATE,
            "Content-Disposition": 'attachment; filename="martsplaza-audit.csv"',
        },
    )


@router.get("/finance/ledger/export")
def export_ledger_csv(
    request: Request,
    limit: int = Query(1000, ge=1, le=5000),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    grant = _require_admin(db, request, user, "finance.read")
    rows = db.execute(
        select(LedgerEntry, LedgerJournal)
        .join(LedgerJournal, LedgerJournal.id == LedgerEntry.journal_id)
        .order_by(LedgerJournal.recorded_at.desc(), LedgerEntry.journal_id.desc(), LedgerEntry.ordinal.asc())
        .limit(limit)
    ).all()
    access.audit(
        db,
        grant,
        "ledger_csv_exported",
        f"staff:{user.id}",
        {"row_count": len(rows)},
    )
    db.commit()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "journal_id",
            "ordinal",
            "order_id",
            "kind",
            "provider",
            "account",
            "amount_minor",
            "currency",
            "recorded_at",
        ]
    )
    for entry, journal in rows:
        writer.writerow(
            [
                str(entry.journal_id),
                entry.ordinal,
                str(journal.order_id),
                journal.kind,
                journal.provider,
                entry.account,
                str(entry.amount_minor),
                journal.currency,
                journal.recorded_at.isoformat() if journal.recorded_at else "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            **PRIVATE,
            "Content-Disposition": 'attachment; filename="martsplaza-ledger.csv"',
        },
    )
