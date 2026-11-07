"""Trusted server-operator diagnostics/recovery. Never expose this as a browser API."""

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow

from .models import EmailDelivery, PushDelivery, RecoveryAudit

MODELS = {"email": EmailDelivery, "push": PushDelivery}
REASONS = {
    "retry_failed": {"configuration_fixed", "provider_recovered", "failure_reviewed"},
    "suppress_uncertain": {"reviewed_no_resend"},
}
STATES = {"queued", "running", "accepted", "failed", "uncertain", "suppressed"}


def model_for(channel):
    if channel not in MODELS:
        raise ValueError("Unknown notification channel")
    return MODELS[channel]


def summary(db, *, now=None):
    now = now or utcnow()
    result = {}
    for channel, model in MODELS.items():
        counts = dict(
            db.execute(select(model.state, func.count()).group_by(model.state)).all()
        )
        oldest = db.scalar(
            select(func.min(model.available_at)).where(model.state == "queued")
        )
        overdue = db.scalar(
            select(func.count())
            .select_from(model)
            .where(model.state == "running", model.lease_until <= now)
        )
        result[channel] = {
            "states": {state: counts.get(state, 0) for state in sorted(STATES)},
            "oldest_queued_at": oldest.isoformat() if oldest else None,
            "expired_running_leases": overdue,
        }
    return result


def listing(db, channel, *, state="failed", limit=25):
    model = model_for(channel)
    if state not in STATES or not 1 <= limit <= 100:
        raise ValueError("Use a known state and a limit between 1 and 100")
    rows = db.scalars(
        select(model)
        .where(model.state == state)
        .order_by(model.updated_at, model.id)
        .limit(limit)
    )
    return [
        {
            "delivery_id": str(row.id),
            "channel": channel,
            "state": row.state,
            "attempts": row.attempts,
            "updated_at": row.updated_at.isoformat(),
        }
        for row in rows
    ]


def recover(
    db,
    channel,
    delivery_id,
    *,
    action,
    expected_updated_at,
    operator_ref,
    reason_code,
    command_id,
    apply=False,
    now=None,
):
    model = model_for(channel)
    delivery_id, command_id = UUID(str(delivery_id)), UUID(str(command_id))
    if action not in REASONS or reason_code not in REASONS[action]:
        raise HTTPException(422, "Use an explicit recovery action and reason code")
    if not re.fullmatch(r"[A-Za-z0-9_.:@/-]{3,160}", operator_ref):
        raise HTTPException(
            422, "Use an accountable operator reference without private free text"
        )
    if expected_updated_at.tzinfo is None or expected_updated_at.utcoffset() is None:
        raise HTTPException(422, "Expected update time must include its timezone")
    expected_updated_at = expected_updated_at.astimezone(UTC)
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                channel,
                str(delivery_id),
                action,
                expected_updated_at.isoformat(),
                operator_ref,
                reason_code,
            ]
        ).encode()
    ).hexdigest()
    if apply:
        # Serialize retries of one command even when they target different rows.
        key = int.from_bytes(command_id.bytes[:8], "big", signed=True)
        db.execute(select(func.pg_advisory_xact_lock(key)))
    previous = db.get(RecoveryAudit, command_id)
    if previous:
        if previous.fingerprint != fingerprint:
            raise HTTPException(
                409, "Recovery command already used for different inputs"
            )
        return {
            "command_id": str(command_id),
            "decision": previous.result_state,
            "replayed": True,
            "dry_run": not apply,
        }
    query = select(model).where(model.id == delivery_id)
    if apply:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if row is None:
        raise HTTPException(404, "Delivery not found")
    if row.updated_at != expected_updated_at:
        raise HTTPException(
            409, "Delivery changed; inspect its current state before recovery"
        )
    required = "failed" if action == "retry_failed" else "uncertain"
    if row.state != required:
        raise HTTPException(
            409,
            "Only failed sends can retry; uncertain sends may only be suppressed after review",
        )
    decision = "queued" if action == "retry_failed" else "suppressed"
    if not apply:
        return {
            "command_id": str(command_id),
            "decision": decision,
            "replayed": False,
            "dry_run": True,
        }
    now = now or utcnow()
    db.add(
        RecoveryAudit(
            command_id=command_id,
            channel=channel,
            delivery_id=row.id,
            action=action,
            operator_ref=operator_ref,
            reason_code=reason_code,
            fingerprint=fingerprint,
            previous_state=row.state,
            previous_attempts=row.attempts,
            previous_updated_at=row.updated_at,
            result_state=decision,
            occurred_at=now,
        )
    )
    if row.recovery_id:
        jobs.cancel_deadline(db, row.recovery_id)
    row.recovery_id = None
    row.lease_id, row.lease_until = None, None
    row.state, row.updated_at = decision, now
    if decision == "queued":
        row.attempts = 0
        row.available_at = now
        jobs.enqueue(db, "notifications." + channel, {"delivery_id": row.id}, now=now)
    db.flush()
    return {
        "command_id": str(command_id),
        "decision": decision,
        "replayed": False,
        "dry_run": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("summary")
    items = commands.add_parser("list")
    items.add_argument("--channel", choices=MODELS, required=True)
    items.add_argument("--state", choices=sorted(STATES), default="failed")
    items.add_argument("--limit", type=int, default=25)
    operation = commands.add_parser("recover")
    operation.add_argument("--channel", choices=MODELS, required=True)
    operation.add_argument("--delivery-id", type=UUID, required=True)
    operation.add_argument("--action", choices=REASONS, required=True)
    operation.add_argument(
        "--expected-updated-at", type=datetime.fromisoformat, required=True
    )
    operation.add_argument("--operator", required=True)
    operation.add_argument("--reason", required=True)
    operation.add_argument("--command-id", type=UUID, required=True)
    operation.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    from api.v1.database import registry  # noqa: F401
    from api.v1.database.db import SessionLocal

    try:
        with SessionLocal.begin() as db:
            if args.command == "summary":
                result = summary(db)
            elif args.command == "list":
                result = listing(db, args.channel, state=args.state, limit=args.limit)
            else:
                result = recover(
                    db,
                    args.channel,
                    args.delivery_id,
                    action=args.action,
                    expected_updated_at=args.expected_updated_at,
                    operator_ref=args.operator,
                    reason_code=args.reason,
                    command_id=args.command_id,
                    apply=args.apply,
                )
        print(json.dumps(result))
    except HTTPException as error:
        raise SystemExit(error.detail) from None
    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
