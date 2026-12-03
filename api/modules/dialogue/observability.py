"""Finite model-call/turn signals; no prompts, identities, prices or key labels."""

from functools import wraps
from time import perf_counter

from api.infrastructure.telemetry import observe, span


def failure(stage, error, *, provider=None):
    from api.infrastructure.diagnostics import (
        DIALOGUE_FAILURE_REASONS,
        DIALOGUE_OUTPUT_ISSUES,
    )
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
    fields = {"stage": stage, "reason": reason}
    if provider in {"gemini", "groq"}:
        fields["provider"] = provider
    issue = getattr(error, "output_issue", None)
    if isinstance(issue, str) and issue in DIALOGUE_OUTPUT_ISSUES:
        fields["output_issue"] = issue
    status = getattr(error, "http_status", None)
    if type(status) is int and 100 <= status <= 599:
        fields["status_code"] = status
    diagnostic("dialogue.failure", **fields)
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
