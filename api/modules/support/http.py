"""Private cookie/CSRF boundary for explicitly invited staff MFA."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from api.modules.admin.auth import PRIVATE
from api.modules.admin.auth import current_admin as current_user
from api.infrastructure.identity.http import current_user as account_current_user
from api.v1.database.db import get_db

from . import access

router = APIRouter(prefix="/api/v1/support", tags=["Human support"])


class InquiryBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: str = Field(min_length=2, max_length=60)
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=10, max_length=2000)
    order_reference: str | None = Field(default=None, max_length=64)


@router.post("/inquiries", status_code=201)
def submit_inquiry(
    body: InquiryBody,
    response: Response,
    user=Depends(account_current_user),
):
    import logging
    from uuid import uuid4

    ref = f"SUP-{uuid4().hex[:8].upper()}"
    logging.getLogger("martsplaza.support").info(
        "support.inquiry.submitted ref=%s user_id=%s category=%s order_ref=%s",
        ref,
        user.id,
        body.category,
        body.order_reference or "",
    )
    response.headers.update(PRIVATE)
    return {
        "reference": ref,
        "status": "received",
        "category": body.category,
        "subject": body.subject,
        "message": "Your support request has been received. Our team will respond via email.",
    }


class Code(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.get("/access")
def status(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    session = request.state.browser_session
    grant = access.member(db, user, session)
    try:
        access.require(db, user, session, grant.permissions[0])
        verified = True
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        verified = False
    response.headers.update(PRIVATE)
    elevation = db.get(access.StaffElevation, session.id)
    return {
        "user_id": str(user.id),
        "mfa_expires_at": elevation.expires_at if verified and elevation else None,
        "staff_name": f"{user.first_name} {user.last_name}".strip(),
        "state": grant.state,
        "permissions": grant.permissions,
        "mfa_verified": verified,
    }


@router.post("/mfa/enroll")
def enroll(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    secret = access.begin_enrollment(db, user, request.state.browser_session)
    db.commit()
    response.headers.update(PRIVATE)
    label = quote("MartsPlaza support:" + user.email, safe="")
    return {
        "secret": secret,
        "authenticator_uri": f"otpauth://totp/{label}?secret={secret}&issuer=MartsPlaza&algorithm=SHA1&digits=6&period=30",
        "expires_in_seconds": 300,
    }


@router.post("/mfa/verify")
def verify(
    body: Code,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    verified = access.verify(db, user, request.state.browser_session, body.code)
    # Invalid OTP attempts must persist rather than roll back when returning 403.
    db.commit()
    if not verified:
        raise HTTPException(
            403, "Invalid or already used verification code", headers=PRIVATE
        )
    response.headers.update(PRIVATE)
    return {"mfa_verified": True}


from uuid import UUID

from fastapi import Query

from api.modules.commerce import human_decisions

from . import cases


@router.get("/cases")
def case_queue(
    request: Request,
    response: Response,
    page: int = Query(1, ge=1, le=500),
    q: str = Query("", max_length=80),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = cases.listing(db, user, request.state.browser_session, page=page, query=q)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/cases/{case_id}")
def case_detail(
    case_id: UUID,
    request: Request,
    response: Response,
    page: int = Query(1, ge=1, le=500),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = cases.read(db, user, request.state.browser_session, case_id, page=page)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/cases/{case_id}/decisions", status_code=201)
def case_decision(
    case_id: UUID,
    body: human_decisions.Decision,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = cases.execute(db, user, request.state.browser_session, case_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/cases/{case_id}/reviews/{review_id}", status_code=201)
def case_review(
    case_id: UUID,
    review_id: UUID,
    body: human_decisions.ReviewDecision,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = cases.execute(
        db, user, request.state.browser_session, case_id, body, review_id=review_id
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/cases/{case_id}/evidence/{evidence_id}")
def case_photo(
    case_id: UUID,
    evidence_id: UUID,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from api.modules.commerce import disputes, evidence

    case = db.get(disputes.DisputeCase, case_id)
    human_decisions.require(
        db, user, case, "read", cases.Authority(request.state.browser_session.id)
    )
    raw = evidence.read_payload(db, case, evidence_id)
    db.commit()
    return Response(
        content=raw,
        media_type="image/webp",
        headers={
            **PRIVATE,
            "Content-Disposition": 'attachment; filename="case-evidence.webp"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


from typing import Literal

from api.modules.commerce import finance_cases

from . import work


class ModerationCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: UUID
    expected_version: UUID
    comment_id: UUID | None = None
    action: Literal["hide", "restore", "no_action"]
    reason: Literal["personal_information", "spam", "threats", "abuse", "no_violation"]


@router.get("/work")
def work_queue(
    request: Request,
    response: Response,
    page: int = Query(1, ge=1, le=500),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = work.listing(db, user, request.state.browser_session, page)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/work/{ident}")
def work_detail(
    ident: UUID,
    request: Request,
    response: Response,
    comments_page: int = Query(1, ge=1, le=500),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = work.read(
        db, user, request.state.browser_session, ident, comments_page=comments_page
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/work/{ident}/moderation")
def moderate(
    ident: UUID,
    body: ModerationCommand,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = work.moderate(db, user, request.state.browser_session, ident, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/work/{ident}/reconciliation")
def reconcile(
    ident: UUID,
    body: finance_cases.Decision,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = work.reconcile(db, user, request.state.browser_session, ident, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/work/{ident}/photos/{photo_id}")
def moderation_photo(
    ident: UUID,
    photo_id: UUID,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from api.modules.engagement.review_models import ReviewPhoto
    from api.modules.media import service as media

    row = work.guard(db, user, request.state.browser_session, ident)
    photo = db.get(ReviewPhoto, photo_id)
    if not row.review_id or not photo or photo.review_id != row.review_id:
        raise HTTPException(404, "Photo unavailable")
    try:
        raw = media.read(photo.id, 768, namespace="reviews")
    except (OSError, FileNotFoundError):
        raise HTTPException(404, "Photo unavailable") from None
    db.commit()
    return Response(
        content=raw,
        media_type="image/webp",
        headers={
            **PRIVATE,
            "Content-Disposition": 'attachment; filename="review-evidence.webp"',
            "X-Content-Type-Options": "nosniff",
        },
    )
