"""Default-denied verified review; no public request can assert transfer finality."""

from typing import Literal
from uuid import UUID, uuid4, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow

from . import ledger, refund_bank
from . import refund_execution as core
from .after_sales_models import AfterSaleSettlement, RefundReceipt, RefundReview
from .service import reject

AUTHORITY = None


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    event_id: str = Field(min_length=1, max_length=200)
    operation_id: UUID
    reference: str
    amount_minor: int = Field(strict=True, gt=0)
    beneficiary_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["resume_lookup", "confirm_paid", "close_unpaid"]
    no_credit_final: bool = Field(default=False, strict=True)
    result: core.Result | None = None
    observed_at: AwareDatetime


def apply(db, fact, *, authority=None, now=None):
    now = now or utcnow()
    authority = authority if authority is not None else AUTHORITY
    if authority is None or not authority.verify(db, fact):
        reject(
            "Refund recovery requires verified partner evidence and authorized review",
            403,
        )
    order, row = core.locked(db, fact.operation_id)
    hashed = ledger.digest(fact.model_dump(mode="json"))
    old = db.scalar(
        select(RefundReview).where(
            RefundReview.provider == fact.provider,
            RefundReview.event_id == fact.event_id,
        )
    )
    if old:
        if old.operation_id != row.id or old.fingerprint != hashed:
            reject("Conflicting refund review evidence")
        return core.dto(row)
    latest = db.scalar(
        select(func.max(RefundReceipt.observed_at)).where(
            RefundReceipt.operation_id == row.id
        )
    )
    prior_review = db.scalar(
        select(func.max(RefundReview.observed_at)).where(
            RefundReview.operation_id == row.id
        )
    )
    latest = (
        max(x for x in [row.submitted_at, latest, prior_review] if x is not None)
        if row.submitted_at
        else latest
    )
    token = refund_bank.secret(db.get(core.RefundBank, row.bank_id))[
        "beneficiary_token"
    ]
    if (
        fact.provider != row.provider
        or fact.reference != row.reference
        or fact.amount_minor != row.amount_minor
        or fact.beneficiary_digest != ledger.digest(token)
        or not row.submitted_at
        or not max(row.submitted_at, latest or row.submitted_at)
        <= fact.observed_at
        <= now
        or row.state
        not in {"failed", "needs_review", "unknown", "pending", "submitting"}
    ):
        reject("Review does not match the unresolved original refund")
    if (
        fact.action == "resume_lookup"
        and db.scalar(
            select(func.count(RefundReview.id)).where(
                RefundReview.operation_id == row.id,
                RefundReview.action == "resume_lookup",
            )
        )
        >= 3
    ):
        reject(
            "Automated lookup recovery is exhausted; authoritative final bank evidence is required"
        )
    result = fact.result
    if fact.action == "confirm_paid":
        if (
            not result
            or result.outcome != "succeeded"
            or result.provider != row.provider
            or result.reference != row.reference
            or result.amount_minor != row.amount_minor
            or result.bank_net_minor != row.amount_minor - row.buyer_withdrawal_fee_minor
            or result.beneficiary_digest != fact.beneficiary_digest
            or result.observed_at != fact.observed_at
            or (
                row.external_operation_id
                and result.external_operation_id != row.external_operation_id
            )
        ):
            reject("Exact original beneficiary bank credit is required")
        other = db.scalar(
            select(core.RefundOperation.id).where(
                core.RefundOperation.provider == row.provider,
                core.RefundOperation.external_operation_id
                == result.external_operation_id,
                core.RefundOperation.id != row.id,
            )
        )
        if other:
            reject("This bank operation belongs to another refund")
        if row.bank_paid_at is None and db.scalar(
            select(RefundReceipt.id).where(
                RefundReceipt.provider == result.provider,
                RefundReceipt.event_id == result.event_id,
            )
        ):
            reject(
                "Fresh authoritative bank evidence is required to resolve a quarantined result"
            )
    elif result is not None:
        reject("Only confirmed bank credit accepts a payment result")
    if fact.action != "confirm_paid" and row.bank_paid_at is not None:
        reject("An actual bank payment cannot be undone or submitted again")
    if fact.action == "close_unpaid" and (
        not fact.no_credit_final
        or db.scalar(
            select(AfterSaleSettlement.id)
            .where(AfterSaleSettlement.operation_id == row.id)
            .limit(1)
        )
    ):
        reject("Authoritative final no-credit evidence is required before replacement")
    audit = RefundReview(
        id=uuid4(),
        operation_id=row.id,
        provider=row.provider,
        event_id=fact.event_id,
        fingerprint=hashed,
        generation=row.review_generation + 1,
        from_state=row.state,
        action=fact.action,
        evidence={
            "reference": row.reference,
            "amount_minor": row.amount_minor,
            "beneficiary_digest": fact.beneficiary_digest,
            "no_credit_final": fact.no_credit_final,
            "result": result.model_dump(mode="json") if result else None,
        },
        observed_at=fact.observed_at,
    )
    db.add(audit)
    db.flush()
    row.review_generation = audit.generation
    row.state = (
        "cancelled"
        if fact.action == "close_unpaid"
        else "succeeded"
        if row.bank_paid_at
        else "unknown"
    )
    db.flush()
    if fact.action == "confirm_paid" and row.bank_paid_at is None:
        return core.observe(db, row.id, result, now=now)
    if fact.action == "resume_lookup":
        jobs.enqueue(db, "commerce.refund.recover", {"refund_id": row.id})
    elif fact.action == "close_unpaid":
        core.enqueue(db, order.id, uuid5(core.NAMESPACE, "review:" + str(audit.id)))
    return core.dto(row)
