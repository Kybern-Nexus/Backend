"""Lookup-only release recovery. Neither a staff annotation nor a bank check clears cash holds."""

import asyncio
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from . import item_release, ledger, payouts, release_orchestration as releases
from .execution_models import ItemRelease
from .orchestration_models import (
    FinanceCase,
    FinanceCaseEvent,
    ReleaseReconciliation,
    ReleaseResponse,
)
from .service import reject


def target(db, case_id):
    case = db.get(FinanceCase, case_id)
    if not case or case.target_kind != "release":
        reject("Release review unavailable", 404)
    payouts.gate(db, case.store_id)
    order, item, intent = releases.locked(db, case.target_id)
    case = db.scalar(
        select(FinanceCase)
        .where(FinanceCase.id == case_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if intent.provider != case.provider or case.store_id != order.store_id:
        reject("Release review does not match this store", 409)
    return case, order, item, intent


def legacy_booking(db, item, intent, approval):
    """Recognize only the exact historical Payluk adapter's immutable binding."""
    from api.infrastructure.payluk_order_models import PaylukOrderBinding

    legacy_operation = "payluk:release:" + intent.reference
    if (
        intent.provider != "payluk"
        or intent.operation_id != legacy_operation
        or not re.fullmatch(r"payluk:credit:[0-9a-f]{24}", approval.operation_id)
    ):
        return None
    binding = db.get(PaylukOrderBinding, item.attempt_id)
    if not binding:
        return None
    return db.scalar(
        select(ItemRelease).where(
            ItemRelease.provider == "payluk",
            ItemRelease.item_id == item.id,
            ItemRelease.operation_id == legacy_operation,
            ItemRelease.event_id == "payluk:release:" + binding.escrow_id,
            ItemRelease.coverage_version == intent.coverage_version,
            ItemRelease.cumulative_quantity == intent.cumulative_quantity,
            ItemRelease.amount_minor == intent.amount_minor,
        )
    )


def finish(db, case_id, result, *, expected_revision, source=None, now=None):
    now = now or utcnow()
    case, order, item, intent = target(db, case_id)
    if case.revision != expected_revision:
        reject(
            "Review changed while Payluk was checked. Refresh before continuing.", 409
        )
    if not case.financial_hold:
        return {"status": "resolved", "changed": False}
    result = releases.Result.model_validate(result)
    payload = result.model_dump(mode="json")
    fingerprint = ledger.digest(payload)
    response = db.scalar(
        select(ReleaseResponse).where(
            ReleaseResponse.intent_id == intent.id,
            ReleaseResponse.provider == result.provider,
            ReleaseResponse.event_id == result.event_id,
            ReleaseResponse.fingerprint == fingerprint,
        )
    )
    if not response:
        response = ReleaseResponse(
            id=uuid4(),
            intent_id=intent.id,
            provider=result.provider,
            event_id=result.event_id,
            fingerprint=fingerprint,
            facts=payload,
            recorded_at=now,
        )
        db.add(response)
        db.flush()
    approval = result.approval
    valid = (
        result.outcome == "approved"
        and approval
        and intent.submitted_at
        and result.provider == intent.provider
        and result.reference == intent.reference
        and intent.submitted_at.replace(microsecond=0) <= result.observed_at <= now
        and approval.item_id == item.id
        and approval.coverage_version == intent.coverage_version
        and item_release.decimal_quantity(approval.cumulative_quantity)
        == intent.cumulative_quantity
        and approval.amount_minor == intent.amount_minor
    )
    if not valid:
        return {
            "status": "review_required",
            "changed": False,
            "reason": "provider_approval_not_confirmed",
        }
    try:
        with db.begin_nested():
            booked = db.scalar(
                select(ItemRelease).where(
                    ItemRelease.provider == approval.provider,
                    ItemRelease.operation_id == approval.operation_id,
                )
            )
            legacy = False
            if booked is None:
                booked = legacy_booking(db, item, intent, approval)
                legacy = booked is not None
            already = booked is not None
            if booked:
                if (
                    booked.item_id != item.id
                    or booked.amount_minor != intent.amount_minor
                    or booked.cumulative_quantity != intent.cumulative_quantity
                ):
                    reject("Recorded release differs from provider approval", 409)
            else:
                # A later/current confirmation is assessed now. The immutable response
                # preserves the provider transaction time; this event records our fresh
                # canonical observation without pretending it was a new provider credit.
                observed = approval.model_copy(
                    update={
                        "event_id": "reconciled:" + str(response.id),
                        "observed_at": now,
                    }
                )
                booked = item_release.apply(
                    db,
                    observed,
                    source or releases.COVERAGE_SOURCE,
                    now=now,
                    review_case_id=case.id,
                )
            proof = ReleaseReconciliation(
                id=uuid4(),
                case_id=case.id,
                case_revision=case.revision,
                response_id=response.id,
                release_id=booked.id,
                outcome="already_booked" if already else "booked",
                recorded_at=now,
            )
            db.add(proof)
            db.flush()
            if (
                intent.operation_id
                and intent.operation_id != approval.operation_id
                and not legacy
            ):
                reject("Recorded release operation differs", 409)
            if intent.state not in {"approved", "needs_review", "pending", "unknown"}:
                reject("Release state requires further review", 409)
            if intent.state != "approved":
                intent.state = "cancelled" if already else "approved"
                if not already:
                    intent.operation_id = approval.operation_id
            intent.reason = (
                "reconciled_legacy_credit"
                if legacy
                else "reconciled_existing_credit"
                if already
                else "reconciled_provider_credit"
            )
            releases.stop(db, intent)
            db.flush()
            db.add(
                FinanceCaseEvent(
                    case_id=case.id,
                    client_id=proof.id,
                    action="provider_reconciled",
                    reason_code=intent.reason,
                    fingerprint=ledger.digest([str(proof.id), fingerprint]),
                    evidence_id=response.id,
                    evidence_kind="provider_response",
                    occurred_at=now,
                )
            )
            db.flush()
            case.financial_hold = False
            case.state = "resolved"
            case.revision += 1
            db.flush()
    except HTTPException as exc:
        # Bounded operator diagnostics; never return provider IDs, bank data or
        # arbitrary exception/SQL text in the recovery response.
        check = {
            "Recorded release differs from provider approval": "recorded_release_mismatch",
            "Recorded release operation differs": "intent_operation_mismatch",
            "Release state requires further review": "release_state_requires_review",
            "Current authoritative dispute coverage is required": "current_coverage_blocked",
            "Release quantity exceeds current eligibility": "no_additional_eligible_release",
            "Conflicting release event": "release_event_conflict",
            "Conflicting release operation": "release_operation_conflict",
        }.get(str(exc.detail), "other_local_check")
        return {
            "status": "review_required",
            "changed": False,
            "reason": "local_release_checks_failed",
            "check": check,
        }
    result = {
        "status": "resolved",
        "changed": True,
        "outcome": "already_booked" if already else "booked",
    }
    if legacy:
        result["legacy_operation_linked"] = True
    return result


async def reconcile(
    factory, case_id, *, adapter=None, config=None, expected_revision=None
):
    """Fresh read only; no submit/resume and no inference from wallet balance."""
    from api.v1.utils.config import settings
    from api.infrastructure.payluk_release import PaylukReleaseAdapter

    config = config or settings
    with factory.begin() as db:
        case, _, _, intent = target(db, case_id)
        if expected_revision is not None and case.revision != expected_revision:
            reject("Review changed; refresh before continuing", 409)
        if not case.financial_hold:
            return {"status": "resolved", "changed": False}
        if intent.provider != "payluk" or not intent.submitted_at:
            reject("A submitted Payluk release is required", 409)
        if intent.lease_until and intent.lease_until > utcnow():
            reject("A release check is already running", 409)
        revision, reference = case.revision, intent.reference
    reader = adapter or PaylukReleaseAdapter(session_factory=factory, config=config)
    try:
        result = await asyncio.wait_for(
            reader.lookup(reference), config.PAYOUT_IO_TIMEOUT_SECONDS
        )
    except (TimeoutError, ValueError):
        return {
            "status": "review_required",
            "changed": False,
            "reason": "provider_check_unavailable",
        }
    if result is None:
        return {
            "status": "review_required",
            "changed": False,
            "reason": "provider_check_unavailable",
        }
    with factory.begin() as db:
        return finish(db, case_id, result, expected_revision=revision)
