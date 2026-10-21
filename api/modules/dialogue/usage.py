"""Aggregate-only operational usage; no chat text, identity or raw provider output."""

from datetime import timedelta, timezone

from sqlalchemy import BigInteger, func, null, select, update

from api.infrastructure.jobs.models import utcnow
from .models import Invocation, Turn


def snapshot(db, limits, *, now=None, day=None):
    now = now or utcnow()
    day = day or now.astimezone(timezone.utc).date()
    priced = (
        Invocation.input_tokens.is_not(None)
        & Invocation.output_tokens.is_not(None)
        & Invocation.thinking_tokens.is_not(None)
        & Invocation.input_rate_microusd.is_not(None)
        & Invocation.output_rate_microusd.is_not(None)
    )
    numerator = (
        Invocation.input_tokens.cast(BigInteger) * Invocation.input_rate_microusd
        + (Invocation.output_tokens.cast(BigInteger) + Invocation.thinking_tokens)
        * Invocation.output_rate_microusd
    )
    calls, reserved, known, estimate = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Invocation.reserved_microusd), 0),
            func.count().filter(priced),
            func.coalesce(func.sum(func.ceil(numerator / 1_000_000)).filter(priced), 0),
        ).where(Invocation.day == day)
    ).one()
    states = dict(
        db.execute(
            select(Invocation.state, func.count())
            .where(Invocation.day == day)
            .group_by(Invocation.state)
        ).all()
    )
    active = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(Invocation.state == "reserved", Invocation.deadline_at > now)
    )
    expired = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(Invocation.state == "reserved", Invocation.deadline_at <= now)
    )
    queued, oldest = db.execute(
        select(func.count(), func.min(Turn.created_at)).where(Turn.state == "queued")
    ).one()
    failures = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(
            Invocation.state == "unavailable",
            Invocation.provider == limits.provider,
            Invocation.model == limits.model,
            Invocation.created_at
            > now - timedelta(seconds=limits.failure_window_seconds),
        )
    )
    return {
        "day_utc": day.isoformat(),
        "calls": calls,
        "reserved_microusd": int(reserved),
        "estimated_reported_microusd": int(estimate),
        "usage_known_calls": known,
        "usage_unknown_calls": calls - known,
        "daily_budget_ratio": float(reserved / limits.daily_microusd),
        "daily_calls_ratio": calls / limits.daily_calls,
        "active_calls": active,
        "expired_calls": expired,
        "queued_turns": queued,
        "oldest_queued_seconds": max(0, (now - oldest).total_seconds())
        if oldest
        else 0,
        "circuit_open": int(failures >= limits.failure_limit),
        "states": {
            key: states.get(key, 0)
            for key in ("reserved", "interpreted", "unavailable", "discarded")
        },
    }


def prune_results(db, *, retention_days=90, batch_size=500, now=None):
    """Redact completed interpretation results, retaining non-rebillable tombstones.

    Never delete accounting/dedupe rows or pending-turn evidence. Historical rates,
    token usage and scope keys remain for reconciliation and idempotency.
    """
    if not 7 <= retention_days <= 365 or not 1 <= batch_size <= 1000:
        raise ValueError("Invalid retention policy")
    cutoff = (now or utcnow()) - timedelta(days=retention_days)
    pending = select(Turn.message_id).where(Turn.state == "queued")
    ids = list(
        db.scalars(
            select(Invocation.message_id)
            .where(
                Invocation.created_at < cutoff,
                Invocation.state != "reserved",
                Invocation.result.is_not(None),
                Invocation.message_id.not_in(pending),
            )
            .order_by(Invocation.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    if ids:
        db.execute(
            update(Invocation)
            .where(Invocation.message_id.in_(ids))
            .values(result=null())
        )
    return len(ids)
