"""Finite model-call/turn signals; no prompts, identities, prices or key labels."""

from functools import wraps
from time import perf_counter
from api.infrastructure.telemetry import span, observe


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
