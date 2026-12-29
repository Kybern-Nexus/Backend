"""Non-financial support review; authorization is unavailable until E-04 supplies it."""

from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from api.infrastructure.jobs.models import utcnow
from api.modules.admin.models import AdminUser
from api.modules.catalog.observability import observed

from .ledger import digest
from .orchestration_models import (
    FinanceCase,
    FinanceCaseEvent,
    PayoutStatementAudit,
    ReleaseIntent,
    ReleaseResponse,
)
from .payout_models import PayoutConflict, PayoutReceipt, PayoutRequest
from .service import reject


class SupportAuthority(Protocol):
    def authorize(self, db, actor, case, action) -> bool: ...


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    action: Literal["acknowledge", "request_evidence", "record_evidence", "keep_held"]
    evidence_id: UUID | None = None
    evidence_kind: Literal[
        "provider_response",
        "provider_conflict",
        "statement_audit",
        "payluk_verification",
        "payluk_poll",
    ] = "provider_response"


@observed("finance.case.open")
def open_case(db, kind, target_id, reason, *, financial_hold=False, now=None):
    if kind not in {"release", "payout", "settlement"}:
        raise ValueError("Unknown financial target")
    now = now or utcnow()
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "finance-case:" + kind + ":" + str(target_id)},
    )
    old = db.scalar(
        select(FinanceCase).where(
            FinanceCase.target_kind == kind, FinanceCase.target_id == target_id
        )
    )
    if old:
        if financial_hold and (not old.financial_hold or old.state == "resolved"):
            reopened = old.state == "resolved"
            old.financial_hold = True
            if reopened:
                old.state = "open"
            old.revision += 1
            db.add(
                FinanceCaseEvent(
                    case_id=old.id,
                    client_id=uuid5(old.id, f"hold:{old.revision}:{reason}"),
                    actor_id=None,
                    action="hold_reopened" if reopened else "hold_escalated",
                    reason_code=reason,
                    fingerprint=digest({"reason": reason, "financial_hold": True}),
                    occurred_at=now,
                )
            )
            db.flush()
        return old
    from .payment_models import PaymentAttempt

    target = db.get(
        PaymentAttempt
        if kind == "settlement"
        else ReleaseIntent
        if kind == "release"
        else PayoutRequest,
        target_id,
    )
    if not target:
        reject("Financial work unavailable", 404)
    if kind in {"release", "settlement"}:
        from .order_models import CheckoutOrder

        store_id = db.get(CheckoutOrder, target.order_id).store_id
    else:
        store_id = target.store_id
    row = FinanceCase(
        id=uuid4(),
        target_kind=kind,
        target_id=target_id,
        store_id=store_id,
        provider=target.provider,
        reason=reason,
        state="open",
        financial_hold=financial_hold,
        revision=0,
        created_at=now,
    )
    db.add(row)
    db.flush()
    from api.modules.support.work import ensure_item

    ensure_item(db, finance_id=row.id)
    return row


@observed("finance.case.decide")
def decide(
    db,
    actor,
    case_id,
    command: Decision,
    authority: SupportAuthority | None = None,
    *,
    now=None,
):
    now = now or utcnow()
    # No merchant/buyer role, verified email or caller flag can grant support power.
    stub = db.get(FinanceCase, case_id)
    if (
        not stub
        or authority is None
        or authority.authorize(db, actor, stub, command.action) is not True
    ):
        reject("Support authorization is required", 403)
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "finance-case:" + stub.target_kind + ":" + str(stub.target_id)},
    )
    row = db.scalar(
        select(FinanceCase)
        .where(FinanceCase.id == case_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if authority.authorize(db, actor, row, command.action) is not True:
        reject("Support authorization is required", 403)
    fingerprint = digest(command.model_dump(mode="json"))
    old = db.scalar(
        select(FinanceCaseEvent).where(
            FinanceCaseEvent.case_id == row.id,
            FinanceCaseEvent.client_id == command.client_id,
        )
    )
    if old:
        if (
            old.fingerprint != fingerprint
            or (old.staff_actor_id or old.actor_id) != actor.id
        ):
            reject("This review command changed")
        return row
    if row.revision != command.expected_revision:
        reject("Review case changed; refresh it")
    latest = db.scalar(
        select(FinanceCaseEvent.occurred_at)
        .where(FinanceCaseEvent.case_id == row.id)
        .order_by(FinanceCaseEvent.occurred_at.desc())
        .limit(1)
    )
    if now < row.created_at or (latest and now < latest):
        reject("Review cannot precede its history")
    if (
        command.evidence_kind in {"payluk_verification", "payluk_poll"}
        and row.target_kind != "settlement"
    ):
        reject("Evidence does not belong to this case", 404)
    if command.action == "record_evidence":
        if row.target_kind == "settlement":
            valid = command.evidence_kind in {
                "payluk_verification",
                "payluk_poll",
            } and bool(
                db.scalar(
                    select(FinanceCaseEvent.id).where(
                        FinanceCaseEvent.case_id == row.id,
                        FinanceCaseEvent.action == "provider_observed",
                        FinanceCaseEvent.evidence_kind == command.evidence_kind,
                        FinanceCaseEvent.evidence_id == command.evidence_id,
                    )
                )
            )
        elif command.evidence_kind == "statement_audit":
            evidence = (
                db.get(PayoutStatementAudit, command.evidence_id)
                if command.evidence_id
                else None
            )
            target = (
                db.get(PayoutRequest, row.target_id)
                if row.target_kind == "payout"
                else None
            )
            valid = bool(
                evidence
                and target
                and evidence.provider == row.provider
                and digest([row.provider, target.reference])
                in evidence.report.get("references", [])
            )
        else:
            evidence = (
                db.get(
                    ReleaseResponse
                    if row.target_kind == "release"
                    else (
                        PayoutConflict
                        if command.evidence_kind == "provider_conflict"
                        else PayoutReceipt
                    ),
                    command.evidence_id,
                )
                if command.evidence_id
                else None
            )
            target = getattr(
                evidence,
                "intent_id" if row.target_kind == "release" else "payout_id",
                None,
            )
            valid = bool(
                evidence
                and target == row.target_id
                and (
                    evidence.provider == row.provider
                    or command.evidence_kind == "provider_conflict"
                )
            )
        if not valid:
            reject("Evidence does not belong to this case", 404)
    elif (
        command.evidence_id is not None or command.evidence_kind != "provider_response"
    ):
        reject("Attach evidence through the evidence action")
    row.state = {
        "acknowledge": "under_review",
        "request_evidence": "awaiting_provider",
        "record_evidence": "under_review",
        "keep_held": "held",
    }[command.action]
    row.revision += 1
    db.add(
        FinanceCaseEvent(
            case_id=row.id,
            client_id=command.client_id,
            actor_id=actor.id if not isinstance(actor, AdminUser) else None,
            staff_actor_id=actor.id if isinstance(actor, AdminUser) else None,
            action=command.action,
            fingerprint=fingerprint,
            evidence_id=command.evidence_id,
            evidence_kind=command.evidence_kind if command.evidence_id else None,
            occurred_at=now,
        )
    )
    # Review never edits balances, clears financial holds, resubmits or claims resolution.
    db.flush()
    return row
