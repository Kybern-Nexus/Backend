"""Composition root; domain services depend only on the Adapter protocol."""

from .adapter import Disabled
from .gemini import Gemini
from .budget import Limits
import ssl
import httpx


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


def configured_limits(settings):
    return Limits(
        daily_microusd=settings.PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD,
        daily_calls=settings.PRICEPAL_MODEL_DAILY_CALLS,
        buyer_per_minute=settings.PRICEPAL_MODEL_BUYER_PER_MINUTE,
        store_per_minute=settings.PRICEPAL_MODEL_STORE_PER_MINUTE,
        input_microusd_per_million=settings.PRICEPAL_MODEL_INPUT_MICROUSD_PER_MILLION,
        output_microusd_per_million=settings.PRICEPAL_MODEL_OUTPUT_MICROUSD_PER_MILLION,
        max_output_tokens=settings.PRICEPAL_MODEL_MAX_OUTPUT_TOKENS,
        timeout_seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
        provider=settings.PRICEPAL_MODEL_PROVIDER,
        model=settings.PRICEPAL_MODEL_NAME,
    )


def configured_adapter(settings, client):
    if settings.PRICEPAL_MODEL_PROVIDER == "disabled":
        return Disabled()
    return Gemini(
        client=client,
        api_key=settings.PRICEPAL_MODEL_API_KEY.get_secret_value(),
        base_url=settings.PRICEPAL_MODEL_BASE_URL,
        model=settings.PRICEPAL_MODEL_NAME,
        max_output_tokens=settings.PRICEPAL_MODEL_MAX_OUTPUT_TOKENS,
    )
