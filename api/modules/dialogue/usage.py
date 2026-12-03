"""Aggregate-only operational usage; no chat text, identity or raw provider output."""

from datetime import timedelta, timezone

from sqlalchemy import BigInteger, func, null, select, update

from api.infrastructure.jobs.models import utcnow

from .models import Invocation, RouteRun, Turn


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
    from api.infrastructure.diagnostics import DIALOGUE_FAILURE_REASONS

    reasons = {}
    for reason, count in db.execute(
        select(Invocation.result["failure_reason"].astext, func.count())
        .where(Invocation.day == day, Invocation.state == "unavailable")
        .group_by(Invocation.result["failure_reason"].astext)
    ):
        safe = reason if reason in DIALOGUE_FAILURE_REASONS else "unknown"
        reasons[safe] = reasons.get(safe, 0) + count
    recent = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(Invocation.created_at > now - timedelta(minutes=1))
    )
    providers = []
    for provider, model, count, cost, failed in db.execute(
        select(
            Invocation.provider,
            Invocation.model,
            func.count(),
            func.sum(Invocation.reserved_microusd),
            func.count().filter(Invocation.state == "unavailable"),
        )
        .where(Invocation.day == day)
        .group_by(Invocation.provider, Invocation.model)
    ):
        if provider in {"gemini", "groq"}:
            providers.append(
                {
                    "provider": provider,
                    "model": model,
                    "calls": count,
                    "reserved_microusd": int(cost),
                    "unavailable": failed,
                }
            )
    return {
        "providers": providers,
        "failure_reasons": reasons,
        "calls_last_minute": recent,
        "limits": {
            "daily_calls": limits.daily_calls,
            "global_calls_per_minute": limits.global_per_minute,
            "buyer_calls_per_minute": limits.buyer_per_minute,
            "store_calls_per_minute": limits.store_per_minute,
            "max_concurrent": limits.max_concurrent,
        },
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
    route_ids = list(
        db.scalars(
            select(RouteRun.message_id)
            .where(
                RouteRun.created_at < cutoff,
                RouteRun.state != "reserved",
                RouteRun.result.is_not(None),
                RouteRun.message_id.not_in(pending),
            )
            .order_by(RouteRun.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    if route_ids:
        db.execute(
            update(RouteRun)
            .where(RouteRun.message_id.in_(route_ids))
            .values(result=null())
        )
    if ids:
        db.execute(
            update(Invocation)
            .where(Invocation.message_id.in_(ids))
            .values(result=null())
        )
    return len(ids) + len(route_ids)
