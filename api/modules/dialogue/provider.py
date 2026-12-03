"""Composition root; domain services depend only on the Adapter protocol."""

import ssl

import httpx

from .adapter import Disabled
from .budget import Limits
from .gemini import Gemini
from .groq import Groq
from .routing import Candidate, Routing


def create_model_client(settings):
    verify = (
        ssl.create_default_context(cafile=settings.SERVICE_CA_FILE)
        if settings.SERVICE_CA_FILE
        else True
    )
    return httpx.AsyncClient(
        verify=verify,
        follow_redirects=False,
        timeout=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
    )


def configured_limits(settings, provider=None):
    provider = provider or settings.PRICEPAL_MODEL_PROVIDER
    groq = provider == "groq"
    return Limits(
        daily_microusd=settings.PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD,
        daily_calls=settings.PRICEPAL_MODEL_DAILY_CALLS,
        max_concurrent=settings.PRICEPAL_MODEL_MAX_CONCURRENT,
        failure_limit=settings.PRICEPAL_MODEL_FAILURE_LIMIT,
        failure_window_seconds=settings.PRICEPAL_MODEL_FAILURE_WINDOW_SECONDS,
        global_per_minute=settings.PRICEPAL_MODEL_GLOBAL_PER_MINUTE,
        buyer_per_minute=settings.PRICEPAL_MODEL_BUYER_PER_MINUTE,
        store_per_minute=settings.PRICEPAL_MODEL_STORE_PER_MINUTE,
        input_microusd_per_million=(
            settings.PRICEPAL_MODEL_GROQ_INPUT_MICROUSD_PER_MILLION
            if groq
            else settings.PRICEPAL_MODEL_INPUT_MICROUSD_PER_MILLION
        ),
        output_microusd_per_million=(
            settings.PRICEPAL_MODEL_GROQ_OUTPUT_MICROUSD_PER_MILLION
            if groq
            else settings.PRICEPAL_MODEL_OUTPUT_MICROUSD_PER_MILLION
        ),
        max_output_tokens=(
            settings.PRICEPAL_MODEL_GROQ_MAX_OUTPUT_TOKENS
            if groq
            else settings.PRICEPAL_MODEL_MAX_OUTPUT_TOKENS
        ),
        provider=provider,
        model=(
            settings.PRICEPAL_MODEL_GROQ_NAME if groq else settings.PRICEPAL_MODEL_NAME
        ),
    )


def provider_key(settings, provider):
    if provider == "groq":
        return settings.PRICEPAL_MODEL_GROQ_API_KEY.get_secret_value()
    if provider == "gemini":
        return settings.PRICEPAL_MODEL_API_KEY.get_secret_value()
    return ""


def configured_available(settings):
    if settings.PRICEPAL_MODEL_PROVIDER == "disabled":
        return False
    return bool(
        provider_key(settings, settings.PRICEPAL_MODEL_PROVIDER)
        or provider_key(settings, settings.PRICEPAL_MODEL_FALLBACK_PROVIDER)
    )


def configured_adapter(settings, client):
    if settings.PRICEPAL_MODEL_PROVIDER == "disabled":
        return Disabled()
    candidates = []
    for provider in dict.fromkeys(
        (settings.PRICEPAL_MODEL_PROVIDER, settings.PRICEPAL_MODEL_FALLBACK_PROVIDER)
    ):
        key = provider_key(settings, provider)
        if not key:
            continue
        limits = configured_limits(settings, provider)
        selected = (Groq if provider == "groq" else Gemini)(
            client=client,
            api_key=key,
            base_url=(
                settings.PRICEPAL_MODEL_GROQ_BASE_URL
                if provider == "groq"
                else settings.PRICEPAL_MODEL_BASE_URL
            ),
            model=limits.model,
            max_output_tokens=limits.max_output_tokens,
            timeout_seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
        )
        candidates.append(Candidate(selected, limits))
    if not candidates:
        return Disabled()
    if (
        len(candidates) == 1
        and candidates[0].limits.provider == settings.PRICEPAL_MODEL_PROVIDER
    ):
        return candidates[0].model
    return Routing(tuple(candidates), settings.PRICEPAL_MODEL_TURN_TIMEOUT_SECONDS)
