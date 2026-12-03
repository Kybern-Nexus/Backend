"""Serialize budget admission across workers before any billable network call."""

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta, timezone

from sqlalchemy import func, select, text

from api.infrastructure.jobs.models import utcnow

from .adapter import ModelUnavailable
from .models import Invocation


@dataclass(frozen=True)
class Limits:
    daily_microusd: int = 1_000_000  # $1/day conservative reservation budget
    max_concurrent: int = 4
    failure_limit: int = 5
    failure_window_seconds: int = 60
    daily_calls: int = 100
    global_per_minute: int = 10
    buyer_per_minute: int = 6
    store_per_minute: int = 30
    input_microusd_per_million: int = 250_000
    output_microusd_per_million: int = 1_500_000
    max_output_tokens: int = 512
    provider: str = "gemini"
    model: str = "gemini-3.1-flash-lite"

    def __post_init__(self):
        if (
            any(
                type(value) is not int or value <= 0
                for value in (
                    self.daily_microusd,
                    self.daily_calls,
                    self.max_concurrent,
                    self.failure_limit,
                    self.failure_window_seconds,
                    self.global_per_minute,
                    self.buyer_per_minute,
                    self.store_per_minute,
                    self.input_microusd_per_million,
                    self.output_microusd_per_million,
                )
            )
            or not 128 <= self.max_output_tokens <= 1024
        ):
            raise ValueError("Invalid model call limits")
        if (
            not self.provider
            or len(self.provider) > 32
            or not self.model
            or len(self.model) > 100
        ):
            raise ValueError("Invalid model identity")

    def reserve_cost(self, context):
        # Deliberately pessimistic: one input token per UTF-8 byte plus a fixed
        # allowance for system/schema/protocol. This is not actual billed usage.
        input_bound = len(context.model_dump_json().encode()) + 8192
        numerator = (
            input_bound * self.input_microusd_per_million
            + self.max_output_tokens * self.output_microusd_per_million
        )
        return (numerator + 999_999) // 1_000_000


def reserve(db, prepared, limits, *, timeout_seconds, now=None, parent_message_id=None):
    now = (now or utcnow()).astimezone(timezone.utc)
    # Fixed lock key, not user-controlled. Held only for a short database-only
    # transaction; never held while waiting for the provider.
    db.execute(text("SELECT pg_advisory_xact_lock(723840921)"))
    existing = db.get(Invocation, prepared.message_id)
    if existing:
        if (
            existing.buyer_id != prepared.buyer_id
            or existing.negotiation_id != prepared.negotiation_id
            or existing.store_id != prepared.store_id
        ):
            raise ModelUnavailable("scope_mismatch")
        return existing, False
    if parent_message_id is not None:
        parent = db.get(Invocation, parent_message_id)
        if (
            not parent
            or parent.state != "reserved"
            or parent.deadline_at <= now
            or (parent.buyer_id, parent.negotiation_id, parent.store_id, parent.fence)
            != (
                prepared.buyer_id,
                prepared.negotiation_id,
                prepared.store_id,
                fence(prepared),
            )
        ):
            raise ModelUnavailable("scope_mismatch")
    active = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(
            Invocation.state == "reserved",
            Invocation.deadline_at > now,
            Invocation.message_id != parent_message_id if parent_message_id else True,
        )
    )
    if active >= limits.max_concurrent:
        raise ModelUnavailable("concurrency_limit")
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
    if failures >= limits.failure_limit:
        raise ModelUnavailable("provider_circuit_open")
    day = now.date()
    calls, cost = db.execute(
        select(
            func.count(), func.coalesce(func.sum(Invocation.reserved_microusd), 0)
        ).where(Invocation.day == day)
    ).one()
    allocation = limits.reserve_cost(prepared.context)
    if calls >= limits.daily_calls:
        raise ModelUnavailable("daily_call_limit")
    if cost + allocation > limits.daily_microusd:
        raise ModelUnavailable("daily_budget")
    recent_calls = db.scalar(
        select(func.count())
        .select_from(Invocation)
        .where(Invocation.created_at > now - timedelta(minutes=1))
    )
    if recent_calls >= limits.global_per_minute:
        raise ModelUnavailable("global_rate_limit")
    from api.modules.conversations import participants

    for column, value, maximum in (
        (Invocation.buyer_id, prepared.buyer_id, limits.buyer_per_minute),
        (Invocation.store_id, prepared.store_id, limits.store_per_minute),
    ):
        count = db.scalar(
            select(func.count())
            .select_from(Invocation)
            .where(
                (
                    (column == value)
                    | column.in_(
                        participants.identities(
                            db, participants.account_id(db, value) or value
                        )
                    )
                )
                if column is Invocation.buyer_id
                else column == value,
                Invocation.created_at > now - timedelta(minutes=1),
            )
        )
        if count >= maximum:
            raise ModelUnavailable(
                "buyer_rate_limit"
                if column is Invocation.buyer_id
                else "store_rate_limit"
            )
    row = Invocation(
        message_id=prepared.message_id,
        negotiation_id=prepared.negotiation_id,
        store_id=prepared.store_id,
        buyer_id=prepared.buyer_id,
        day=day,
        created_at=now,
        deadline_at=now + timedelta(seconds=timeout_seconds + 5),
        reserved_microusd=allocation,
        provider=limits.provider,
        model=limits.model,
        output_token_limit=limits.max_output_tokens,
        input_rate_microusd=limits.input_microusd_per_million,
        output_rate_microusd=limits.output_microusd_per_million,
        state="reserved",
        fence=fence(prepared),
    )
    db.add(row)
    db.flush()
    return row, True


def fence(prepared):
    data = [
        prepared.message_version,
        prepared.epoch,
        prepared.policy_token,
        prepared.product_version,
        prepared.variant_version,
        [str(x) for x in prepared.offer_marker],
    ]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def finish(db, message_id, state, result=None, usage=None):
    row = db.get(Invocation, message_id, with_for_update=True)
    if row.state != "reserved":
        raise ModelUnavailable("invocation_already_finished")
    row.state, row.result = state, result
    if usage is not None:
        row.input_tokens = usage.input_tokens
        row.output_tokens = usage.output_tokens
        row.thinking_tokens = usage.thinking_tokens


def replay(row, *, now=None):
    if row.state == "reserved":
        if row.deadline_at <= (now or utcnow()):
            from .observability import failure

            failure("recovery", "reservation_expired")
        return {
            "status": "pending"
            if row.deadline_at > (now or utcnow())
            else "unavailable",
            "proposal": None,
            "creates_agreement": False,
        }
    return row.result or {
        "status": "discarded" if row.state == "discarded" else "unavailable",
        "proposal": None,
        "creates_agreement": False,
    }
