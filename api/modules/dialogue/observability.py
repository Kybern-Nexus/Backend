"""Finite model-call/turn signals; no prompts, identities, prices or key labels."""

from functools import wraps
from time import perf_counter

from api.infrastructure.telemetry import observe, span


def failure(stage, error):
    from api.infrastructure.diagnostics import DIALOGUE_FAILURE_REASONS
    from api.infrastructure.telemetry import diagnostic

    reason = (
        "timeout"
        if isinstance(error, TimeoutError)
        else (
            error
            if isinstance(error, str)
            else error.args[0]
            if error.args
            else "unknown"
        )
    )
    reason = (
        reason
        if isinstance(reason, str) and reason in DIALOGUE_FAILURE_REASONS
        else "unknown"
    )
    diagnostic("dialogue.failure", stage=stage, reason=reason)
    return reason


def observed(operation):
    def decorate(function):
        @wraps(function)
        async def run(*args, **kwargs):
            started, outcome = perf_counter(), "failed"
            try:
                with span(operation):
                    result = await function(*args, **kwargs)
                if isinstance(result, dict):
                    outcome = {"interpreted": "completed", "pending": "pending"}.get(
                        result.get("status"), "failed"
                    )
                else:
                    outcome = "completed"
                return result
            finally:
                observe(operation, outcome, perf_counter() - started)

        return run

    return decorate
