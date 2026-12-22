"""Fenced failover. Every network attempt has its own durable budget reservation."""

from dataclasses import dataclass, replace
from datetime import timedelta
from time import perf_counter
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.telemetry import diagnostic

from . import adapter, budget, context, expression
from .interpretation import fast_interpret, propose
from .models import Invocation, RouteRun
from .observability import failure


@dataclass(frozen=True, repr=False)
class Candidate:
    model: object
    limits: budget.Limits

    def __post_init__(self):
        if (
            self.limits.provider not in {"gemini", "groq"}
            or getattr(self.model, "model_name", self.limits.model) != self.limits.model
            or getattr(self.model, "max_output_tokens", self.limits.max_output_tokens)
            > self.limits.max_output_tokens
        ):
            raise ValueError("Provider and budget configuration must agree")


@dataclass(frozen=True, repr=False)
class Routing:
    candidates: tuple[Candidate, ...]
    timeout_seconds: float = 30

    def __post_init__(self):
        if (
            not 1 <= len(self.candidates) <= 2
            or not 1 <= self.timeout_seconds <= 60
            or len({c.limits.provider for c in self.candidates}) != len(self.candidates)
        ):
            raise ValueError("Invalid bounded route configuration")
        shared = (
            "daily_microusd",
            "daily_calls",
            "max_concurrent",
            "global_per_minute",
            "buyer_per_minute",
            "store_per_minute",
        )
        if any(
            len({getattr(c.limits, field) for c in self.candidates}) != 1
            for field in shared
        ):
            raise ValueError("All providers must share admission caps")


def replay(row, prepared):
    if (row.buyer_id, row.negotiation_id, row.store_id, row.fence) != (
        prepared.buyer_id,
        prepared.negotiation_id,
        prepared.store_id,
        budget.fence(prepared),
    ):
        return {"status": "discarded", "proposal": None, "creates_agreement": False}
    if (
        isinstance(row, RouteRun)
        and row.state == "reserved"
        and row.deadline_at <= utcnow()
    ):
        row.state = "unavailable"
        row.result = {
            "status": "unavailable",
            "proposal": None,
            "creates_agreement": False,
            "failure_reason": failure("recovery", "reservation_expired"),
        }
    return budget.replay(row)


def claim(db, prepared, timeout):
    # The caller holds the same conversation/controller locks as normal turns.
    legacy = db.get(Invocation, prepared.message_id)
    if legacy:
        return replay(legacy, prepared), False
    row = db.get(RouteRun, prepared.message_id, with_for_update=True)
    if row:
        return replay(row, prepared), False
    row = RouteRun(
        message_id=prepared.message_id,
        negotiation_id=prepared.negotiation_id,
        store_id=prepared.store_id,
        buyer_id=prepared.buyer_id,
        fence=budget.fence(prepared),
        state="reserved",
        created_at=utcnow(),
        deadline_at=utcnow() + timedelta(seconds=timeout + 5),
    )
    db.add(row)
    db.flush()
    return None, True


def guard(db, actor, prepared):
    context.revalidate(db, actor, prepared)
    row = db.get(RouteRun, prepared.message_id, with_for_update=True)
    if (
        not row
        or row.state != "reserved"
        or row.deadline_at <= utcnow()
        or row.fence != budget.fence(prepared)
    ):
        raise adapter.ModelUnavailable("turn_timeout")
    return row


def finish(factory, prepared, result):
    with factory.begin() as db:
        row = db.get(RouteRun, prepared.message_id, with_for_update=True)
        if row and row.state == "reserved":
            row.state, row.result = result["status"], result


async def routed_turn(factory, prepared, route, *, timeout_seconds=8):
    actor = SimpleNamespace(id=prepared.buyer_id)
    with factory.begin() as db:
        context.revalidate(db, actor, prepared)
        previous, admitted = claim(db, prepared, route.timeout_seconds)
        if not admitted:
            return previous
    deadline = perf_counter() + route.timeout_seconds
    unavailable = {
        "status": "unavailable",
        "proposal": None,
        "creates_agreement": False,
    }
    unhealthy = set()

    async def stage(name, candidates, request, transform):
        last = "provider_unavailable"
        for position, candidate in enumerate(candidates):
            provider = candidate.limits.provider
            if provider in unhealthy:
                continue
            remaining = min(timeout_seconds, deadline - perf_counter())
            if remaining <= 0:
                raise adapter.ModelUnavailable("turn_timeout")
            attempt_id = uuid5(
                NAMESPACE_URL, f"marts-route-v1:{prepared.message_id}:{name}:{provider}"
            )
            attempt = replace(prepared, message_id=attempt_id, context=request)
            try:
                with factory.begin() as db:
                    guard(db, actor, prepared)
                    _, reserved = budget.reserve(
                        db, attempt, candidate.limits, timeout_seconds=remaining
                    )
                    if not reserved:
                        # A potentially billed attempt is never replayed after a crash.
                        raise adapter.ModelUnavailable("scope_mismatch")
            except adapter.ModelUnavailable as error:
                last = failure("admission", error, provider=provider)
                if last == "provider_circuit_open":
                    unhealthy.add(provider)
                    continue
                # Shared local caps cannot be bypassed by changing provider.
                raise
            usage = None
            try:
                if name == "interpretation":
                    completion = await adapter.interpret(
                        candidate.model, request, timeout_seconds=remaining
                    )
                else:
                    completion = await expression.generate(
                        candidate.model, request, remaining
                    )
                usage = completion.usage
                value = transform(completion)
            except HTTPException:
                with factory.begin() as db:
                    budget.finish(db, attempt_id, "discarded", usage=usage)
                raise
            except (adapter.ModelUnavailable, TimeoutError) as error:
                last = failure(name, error, provider=provider)
                unhealthy.add(provider)
                with factory.begin() as db:
                    budget.finish(
                        db, attempt_id, "unavailable", {"failure_reason": last}, usage
                    )
                following = next(
                    (
                        c
                        for c in candidates[position + 1 :]
                        if c.limits.provider not in unhealthy
                    ),
                    None,
                )
                if following is not None:
                    diagnostic(
                        "dialogue.failover",
                        stage=name,
                        reason=last,
                        source_provider=provider,
                        target_provider=following.limits.provider,
                    )
                continue
            try:
                with factory.begin() as db:
                    guard(db, actor, prepared)
                    budget.finish(db, attempt_id, "interpreted", usage=usage)
            except (HTTPException, adapter.ModelUnavailable):
                with factory.begin() as db:
                    budget.finish(db, attempt_id, "discarded", usage=usage)
                raise
            return value, candidate
        raise adapter.ModelUnavailable(last)

    try:
        fast = fast_interpret(prepared.context.latest_buyer_text, prepared.context)
        if fast is not None:
            proposal = propose(
                prepared.context.latest_buyer_text, fast, prepared.context
            )
            selected = route.candidates[0]
        else:
            proposal, selected = await stage(
                "interpretation",
                route.candidates,
                prepared.context,
                lambda result: propose(
                    prepared.context.latest_buyer_text,
                    result.interpretation,
                    prepared.context,
                ),
            )
        with factory.begin() as db:
            guard(db, actor, prepared)
        original, action, request = expression.prepare(
            factory, actor, prepared, proposal
        )
        response = {
            "status": "interpreted",
            "proposal": proposal.model_dump(),
            "creates_agreement": False,
        }
        order = (selected,) + tuple(c for c in route.candidates if c is not selected)
        try:
            envelope, _ = await stage(
                "writing",
                order,
                request,
                lambda result: expression.render(
                    prepared, proposal, result, original, action
                ),
            )
            response["expression"] = envelope
        except adapter.ModelUnavailable as error:
            # Valid interpretation/price still has a safe backend reply if writing fails.
            failure("writing", error)
        with factory.begin() as db:
            row = guard(db, actor, prepared)
            row.state, row.result = "interpreted", response
        return response
    except HTTPException:
        result = {**unavailable, "status": "discarded"}
        finish(factory, prepared, result)
        raise
    except adapter.ModelUnavailable as error:
        result = {**unavailable, "failure_reason": failure("interpretation", error)}
        finish(factory, prepared, result)
        return result
