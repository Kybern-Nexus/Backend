"""No model call while a business transaction/authority lock is held."""

from types import SimpleNamespace

from fastapi import HTTPException

from . import adapter, budget, context
from .interpretation import fast_interpret, propose
from .observability import failure, observed


@observed("dialogue.interpret")
async def interpret_turn(
    factory,
    *,
    buyer_id,
    negotiation_id,
    message_id,
    model: adapter.Adapter,
    timeout_seconds=8,
    limits: budget.Limits | None = None,
):
    if not 0 < timeout_seconds <= 30:
        raise ValueError("Invalid model timeout")
    actor = SimpleNamespace(id=buyer_id)
    with factory.begin() as db:
        prepared = context.prepare(db, actor, negotiation_id, message_id)
    from .models import RouteRun
    from .routing import Routing, replay, routed_turn

    unavailable = {
        "status": "unavailable",
        "proposal": None,
        "creates_agreement": False,
    }
    if isinstance(model, adapter.Disabled):
        failure("configuration", "disabled")
        return unavailable
    if isinstance(model, Routing):
        return await routed_turn(
            factory, prepared, model, timeout_seconds=timeout_seconds
        )
    with factory.begin() as db:
        routed = db.get(RouteRun, message_id)
        if routed:
            return replay(routed, prepared)
    limits = limits or budget.Limits()
    if (
        getattr(model, "max_output_tokens", limits.max_output_tokens)
        > limits.max_output_tokens
        or getattr(model, "model_name", limits.model) != limits.model
    ):
        raise ValueError("Model and budget configuration must agree")
    try:
        with factory.begin() as db:
            row, admitted = budget.reserve(
                db,
                prepared,
                limits,
                timeout_seconds=timeout_seconds
                * (2 if callable(getattr(model, "compose", None)) else 1),
            )
            if not admitted:
                if row.fence != budget.fence(prepared):
                    return {
                        "status": "discarded",
                        "proposal": None,
                        "creates_agreement": False,
                    }
                return budget.replay(row)
    except adapter.ModelUnavailable as error:
        failure("admission", error)
        return unavailable
    # Only the public provider DTO is supplied. Internal scope never reaches model.
    fast = fast_interpret(prepared.context.latest_buyer_text, prepared.context)
    if fast is not None:
        result = adapter.Completion(fast)
    else:
        try:
            result = await adapter.interpret(
                model, prepared.context, timeout_seconds=timeout_seconds
            )
        except adapter.ModelUnavailable as error:
            unavailable["failure_reason"] = failure("interpretation", error)
            with factory.begin() as db:
                budget.finish(db, message_id, "unavailable", unavailable)
            return unavailable
    try:
        with factory.begin() as db:
            context.revalidate(db, actor, prepared)
            proposal = propose(
                prepared.context.latest_buyer_text,
                result.interpretation,
                prepared.context,
            )
            response = {
                "status": "interpreted",
                "proposal": proposal.model_dump(),
                "creates_agreement": False,
            }
        if callable(getattr(model, "compose", None)):
            from .expression import compose_turn

            expression = await compose_turn(
                factory, actor, prepared, proposal, model, limits, timeout_seconds
            )
            if expression:
                response["expression"] = expression
        with factory.begin() as db:
            context.revalidate(db, actor, prepared)
            budget.finish(db, message_id, "interpreted", response, result.usage)
    except HTTPException:
        with factory.begin() as db:
            budget.finish(db, message_id, "discarded", usage=result.usage)
        raise
    # A later durable runner must fence once again when committing an actual action.
    return response
