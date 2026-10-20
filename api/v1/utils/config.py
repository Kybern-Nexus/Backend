"""Compatibility import; infrastructure owns validated server configuration."""

from api.infrastructure.settings import Settings, load_settings

settings = load_settings()
