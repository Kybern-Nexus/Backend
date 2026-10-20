"""Bounded catalog attempt/duration signals; no SKU, prices, quantities or text."""

from functools import wraps
from time import perf_counter
from api.infrastructure.telemetry import span, observe


def observed(operation):
    def decorate(function):
        @wraps(function)
        def run(*args, **kwargs):
            started = perf_counter()
            outcome = "failed"
            try:
                with span(operation):
                    result = function(*args, **kwargs)
                outcome = "completed"
                return result
            finally:
                observe(operation, outcome, perf_counter() - started)

        return run

    return decorate
