"""Provider selection belongs in infrastructure, outside shipping policy."""

import hashlib

from .shipbubble import ShipbubbleConfig
from .shipbubble_adapter import ShipbubblePreparation


def validate_provider(config):
    if config.SHIPPING_PROVIDER != "shipbubble":
        raise ValueError("Shipping provider is disabled or unavailable")
    ShipbubbleConfig(
        config.SHIPBUBBLE_API_KEY.get_secret_value(), config.SHIPBUBBLE_API_BASE_URL
    )


def adapter_for(config):
    validate_provider(config)
    return ShipbubblePreparation(config)


def provider_scope(config):
    validate_provider(config)
    return hashlib.sha256(
        (
            config.SHIPBUBBLE_API_BASE_URL
            + "\0"
            + config.SHIPBUBBLE_API_KEY.get_secret_value()
        ).encode()
    ).hexdigest()


def provider_environment(config):
    validate_provider(config)
    return ShipbubbleConfig(
        config.SHIPBUBBLE_API_KEY.get_secret_value(), config.SHIPBUBBLE_API_BASE_URL
    ).environment
