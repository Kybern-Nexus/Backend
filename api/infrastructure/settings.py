"""Validated server-only configuration. No network calls during construction."""

import base64
import json
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    GUEST_CONVERSATION_WRITE_PER_MINUTE: int = Field(default=60, ge=1, le=1000)
    GUEST_CONVERSATION_IP_PER_MINUTE: int = Field(default=180, ge=1, le=5000)
    GUEST_SESSION_CREATE_PER_MINUTE: int = Field(default=20, ge=1, le=1000)
    STOCK_RESERVATION_SWEEP_SECONDS: int = Field(default=30, ge=1, le=3600)
    STOCK_RESERVATION_BATCH_SIZE: int = Field(default=100, ge=1, le=1000)
    COMMERCE_RETENTION_ENABLED: bool = True
    COMMERCE_RETENTION_DAYS: int = Field(default=30, ge=1, le=365)
    COMMERCE_RETENTION_BATCH_SIZE: int = Field(default=100, ge=1, le=1000)
    COMMERCE_RETENTION_INTERVAL_SECONDS: int = Field(default=3600, ge=60, le=86400)
    CHECKOUT_REVIEW_MAX_ACTIVE: int = Field(default=20, ge=1, le=100)
    CHECKOUT_REVIEW_TTL_SECONDS: int = Field(default=900, ge=60, le=86400)

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    DEBUG: bool = False
    DB_HOST: str = Field(min_length=1)
    DB_PORT: int = Field(default=5432, ge=1, le=65535)
    DB_USER: str = Field(min_length=1)
    DB_PASSWORD: SecretStr
    DB_NAME: str = Field(min_length=1)
    DB_SSLMODE: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = (
        "prefer"
    )
    DB_SSLROOTCERT: str | None = None
    DB_CONNECT_TIMEOUT: int = Field(default=10, ge=1, le=120)
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_POOL_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT_SECONDS: float = Field(default=5, ge=0.1, le=60)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=30, le=86400)
    SECRET_KEY: SecretStr
    JWT_SECRET: SecretStr = SecretStr("")
    ALGORITHM: Literal["HS256"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, gt=0, le=60)
    AUTH_TOKEN_ISSUER: str = "martsplaza"
    AUTH_TOKEN_AUDIENCE: str = "martsplaza-browser"
    AUTH_RATE_IP_PER_MINUTE: int = Field(default=1000, ge=10, le=100000)
    AUTH_MAX_BODY_BYTES: int = Field(default=16384, ge=1024, le=65536)
    SESSION_ABSOLUTE_DAYS: int = Field(default=30, ge=1, le=90)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, gt=0)
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    FRONTEND_URL: str = "http://localhost:3000"
    REDIS_URL: SecretStr = SecretStr("")
    REDIS_HOST: str = Field(
        default="localhost",
        validation_alias=AliasChoices("REDIS_HOST", "REDIS_CLOUD_HOST"),
    )
    REDIS_PASSWORD: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("REDIS_PASSWORD", "REDIS_CLOUD_PASSWORD"),
    )
    REDIS_PORT: int = Field(default=6379, ge=1, le=65535)
    REDIS_DB: int = Field(default=0, ge=0)
    REDIS_USERNAME: str = "default"
    REDIS_TLS: bool = False
    IO_TIMEOUT_SECONDS: float = Field(default=10, gt=0, le=120)
    IO_CONNECT_TIMEOUT_SECONDS: float = Field(default=5, gt=0, le=60)
    IO_RETRY_ATTEMPTS: int = Field(default=3, ge=0, le=10)
    BROKER_URL: SecretStr = SecretStr("")
    TASK_QUEUE: str = Field(default="martsplaza.tasks.v1", min_length=1)
    DIALOGUE_QUEUE_SUFFIX: str = Field(
        default="dialogue", pattern=r"^[a-z][a-z0-9_-]{0,31}$"
    )
    NOTIFICATION_QUEUE_SUFFIX: str = Field(
        default="notifications", pattern=r"^[a-z][a-z0-9_-]{0,31}$"
    )
    SEARCH_QUEUE_SUFFIX: str = Field(
        default="search", pattern=r"^[a-z][a-z0-9_-]{0,31}$"
    )
    DEAD_LETTER_QUEUE: str = Field(default="martsplaza.dead", min_length=1)
    TASK_QUEUE_TYPE: Literal["classic", "quorum"] = "classic"
    TASK_EXCHANGE: str = Field(default="martsplaza.tasks", min_length=1)
    DEAD_LETTER_EXCHANGE: str = Field(default="martsplaza.dead", min_length=1)
    BACKGROUND_METRICS_INTERVAL_SECONDS: int = Field(default=60, ge=5, le=300)
    OUTBOX_METRICS_QUERY_TIMEOUT_MS: int = Field(default=1000, ge=10, le=10000)
    OUTBOX_LANE_BATCH_SIZE: int = Field(default=25, ge=1, le=250)
    OUTBOX_BATCH_SIZE: int = Field(default=100, ge=1, le=1000)
    OUTBOX_POLL_SECONDS: float = Field(default=1, ge=0.1, le=60)
    OUTBOX_INTERACTIVE_IDLE_POLL_SECONDS: float = Field(default=2, ge=0.1, le=10)
    OUTBOX_IDLE_POLL_SECONDS: float = Field(default=10, ge=0.1, le=10)
    OUTBOX_REDELIVERY_SECONDS: float = Field(default=60, ge=5, le=86400)
    OUTBOX_MAX_PUBLISH_ATTEMPTS: int = Field(default=8, ge=1, le=100)
    WORK_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=100)
    PAYOUT_EXECUTION_LEASE_SECONDS: int = Field(default=120, ge=30, le=3600)
    PAYOUT_MAX_ALLOCATION_ITEMS: int = Field(default=1000, ge=1, le=10000)
    PAYOUT_IO_TIMEOUT_SECONDS: float = Field(default=30, ge=0.1, le=300)
    PAYOUT_LOOKUP_DELAY_SECONDS: int = Field(default=60, ge=5, le=3600)
    PAYOUT_LOOKUP_MAX_ATTEMPTS: int = Field(default=12, ge=1, le=1000)
    WORK_RETRY_BASE_SECONDS: float = Field(default=2, gt=0, le=300)
    WORK_RETRY_MAX_SECONDS: float = Field(default=300, gt=0, le=86400)
    SEARCH_URL: SecretStr = SecretStr("")
    SEARCH_API_KEY: SecretStr = SecretStr("")
    SEARCH_INDEX: str = Field(
        default="martsplaza-products-v1", pattern=r"^[a-z0-9][a-z0-9_-]*$"
    )
    SEARCH_BATCH_SIZE: int = Field(default=25, ge=1, le=200)
    SEARCH_POLL_SECONDS: float = Field(default=2, gt=0, le=60)
    SEARCH_IDLE_POLL_SECONDS: float = Field(default=10, gt=0, le=10)
    SEARCH_LEASE_SECONDS: int = Field(default=60, ge=10, le=600)
    NOTIFICATION_EMAIL_MAX_ATTEMPTS: int = Field(default=4, ge=1, le=10)
    NOTIFICATION_EMAIL_LEASE_SECONDS: int = Field(default=300, ge=60, le=3600)
    NOTIFICATION_EMAIL_RETRY_SECONDS: int = Field(default=30, ge=1, le=300)
    NOTIFICATION_PUSH_MAX_ATTEMPTS: int = Field(default=4, ge=1, le=10)
    NOTIFICATION_PUSH_LEASE_SECONDS: int = Field(default=300, ge=60, le=3600)
    NOTIFICATION_PUSH_RETRY_SECONDS: int = Field(default=30, ge=1, le=300)
    WEB_PUSH_DELIVERY_ENABLED: bool = False
    WEB_PUSH_VAPID_PRIVATE_KEY: SecretStr = SecretStr("")
    WEB_PUSH_VAPID_SUBJECT: str = ""
    WEB_PUSH_TTL_SECONDS: int = Field(default=3600, ge=0, le=86400)
    WEB_PUSH_SUBSCRIPTION_MAX_AGE_DAYS: int = Field(default=90, ge=1, le=365)
    WEB_PUSH_REGISTRATION_ENABLED: bool = False
    WEB_PUSH_VAPID_PUBLIC_KEY: str = ""
    WEB_PUSH_ENCRYPTION_KEYS: SecretStr = SecretStr("{}")
    WEB_PUSH_ACTIVE_KEY_ID: str = "v1"
    WEB_PUSH_ALLOWED_HOSTS: list[str] = [
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "web.push.apple.com",
    ]
    CONVERSATION_ENCRYPTION_KEYS: SecretStr = SecretStr("")
    SHIPPING_PROVIDER: Literal["disabled", "shipbubble"] = "disabled"
    SHIPPING_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices("SHIPPING_ENABLED", "SHIPPING_SANDBOX_ENABLED"),
    )
    SHIPPING_BOOKING_ENABLED: bool = True
    SHIPPING_TRACKING_ENABLED: bool = True
    SHIPPING_WEBHOOK_ENABLED: bool = True
    SHIPPING_TRACKING_INTERVAL_SECONDS: int = Field(default=900, ge=60, le=86400)
    SHIPPING_TRACKING_WINDOW_SECONDS: int = Field(
        default=7776000, ge=86400, le=31536000
    )
    SHIPBUBBLE_API_KEY: SecretStr = SecretStr("")
    SHIPBUBBLE_API_BASE_URL: str = "https://api.shipbubble.com/v1"
    SHIPPING_ENCRYPTION_KEYS: SecretStr = SecretStr("{}")
    SHIPPING_ACTIVE_KEY_ID: str = "v1"
    SHIPPING_ALLOWED_CITIES: list[str] = Field(default_factory=list)
    SHIPPING_ALLOWED_STATES: list[str] = Field(default_factory=list)
    SHIPPING_DOCUMENT_ALLOWED_HOSTS: list[str] = Field(
        default_factory=lambda: ["storage.googleapis.com"]
    )
    SHIPPING_TIMEZONE: str = "Africa/Lagos"
    SHIPPING_TIMEOUT_SECONDS: float = Field(default=20, ge=1, le=30)
    SHIPPING_API_MIN_INTERVAL_SECONDS: float = Field(default=2, ge=1, le=60)
    SHIPPING_ADDRESS_TTL_SECONDS: int = Field(default=604800, ge=300, le=2592000)
    SHIPPING_SELECTION_PRICE_WEIGHT: float = Field(default=0.6, ge=0, le=1)
    SHIPPING_QUOTE_TTL_SECONDS: int = Field(default=900, ge=60, le=3600)

    PAYLUK_API_BASE_URL: str = "https://staging.api.payluk.ng"
    PAYLUK_CHECKOUT_BASE_URL: str = "https://staging.live.payluk.ng"
    PAYLUK_SECRET_KEY: SecretStr = SecretStr("")
    PAYLUK_PUBLIC_KEY: SecretStr = SecretStr("")
    PAYLUK_MERCHANT_ID: int = Field(default=0, ge=0, le=9223372036854775807)
    PAYLUK_SANDBOX_CHECKOUT_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_CHECKOUT_ENABLED", "PAYLUK_SANDBOX_CHECKOUT_ENABLED"
        ),
    )
    PAYLUK_FINANCIAL_TERMS_ACCEPTED: bool = False
    PAYLUK_CHECKOUT_WIDGET_URL: str = (
        "https://checkout.payluk.ng/escrow-checkout.min.js"
    )
    PAYLUK_STAGING_ONBOARDING_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_ONBOARDING_ENABLED", "PAYLUK_STAGING_ONBOARDING_ENABLED"
        ),
    )
    PAYLUK_STAGING_WEBHOOK_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_WEBHOOK_ENABLED", "PAYLUK_STAGING_WEBHOOK_ENABLED"
        ),
    )
    PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_WEBHOOK_DISCOVERY_ENABLED",
            "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED",
        ),
    )
    PAYLUK_STAGING_RECONCILIATION_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_RECONCILIATION_ENABLED", "PAYLUK_STAGING_RECONCILIATION_ENABLED"
        ),
    )
    PAYLUK_STAGING_REVIEW_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_REVIEW_ENABLED", "PAYLUK_STAGING_REVIEW_ENABLED"
        ),
    )
    PAYLUK_REVIEW_MAX_REVERIFICATIONS: int = Field(default=3, ge=1, le=10)
    PAYLUK_STAGING_APPLY_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_APPLY_ENABLED", "PAYLUK_STAGING_APPLY_ENABLED"
        ),
    )
    PAYLUK_STAGING_CAPTURE_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_CAPTURE_ENABLED", "PAYLUK_STAGING_CAPTURE_ENABLED"
        ),
    )
    PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_SETTLEMENT_POLL_ENABLED", "PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED"
        ),
    )
    PAYLUK_STAGING_COMMISSION_POLL_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_COMMISSION_POLL_ENABLED", "PAYLUK_STAGING_COMMISSION_POLL_ENABLED"
        ),
    )
    PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS: int = Field(default=900, ge=60, le=86400)
    PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS: int = Field(
        default=3600, ge=120, le=172800
    )
    PAYLUK_COMMISSION_POLL_WINDOW_SECONDS: int = Field(
        default=2592000, ge=86400, le=7776000
    )
    PAYLUK_STAGING_BUYER_WALLET_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_BUYER_WALLET_ENABLED", "PAYLUK_STAGING_BUYER_WALLET_ENABLED"
        ),
    )
    PAYLUK_STANDARD_MINIMUM_MINOR: int = Field(
        default=100000, ge=1, le=9007199254740991
    )
    PAYLUK_TRANSFER_MINIMUM_MINOR: int = Field(
        default=100000, ge=1, le=9007199254740991
    )
    PAYLUK_STAGING_SELLER_BANK_ENABLED: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PAYLUK_SELLER_BANK_ENABLED", "PAYLUK_STAGING_SELLER_BANK_ENABLED"
        ),
    )
    PAYLUK_SELLER_BANK_TTL_SECONDS: int = Field(default=31536000, ge=300, le=315360000)
    PAYLUK_SETTLEMENT_POLL_INTERVAL_SECONDS: int = Field(default=900, ge=60, le=86400)
    PAYLUK_SETTLEMENT_POLL_WINDOW_SECONDS: int = Field(
        default=2592000, ge=86400, le=7776000
    )
    PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS: int = Field(default=120, ge=30, le=600)
    PAYLUK_VERIFICATION_MAX_ATTEMPTS: int = Field(default=6, ge=1, le=20)
    PAYLUK_VERIFICATION_TIMEOUT_SECONDS: float = Field(default=20, ge=1, le=30)
    PAYLUK_VERIFICATION_LEASE_SECONDS: int = Field(default=60, ge=45, le=300)
    PAYLUK_API_MIN_INTERVAL_SECONDS: int = Field(default=6, ge=6, le=3600)
    PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS: int = Field(default=300, ge=30, le=3600)
    PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS: int = Field(default=86400, ge=300, le=604800)
    PAYLUK_PROFILE_BINDING_KEY: SecretStr = SecretStr("")
    PAYLUK_ENCRYPTION_KEYS: SecretStr = SecretStr("{}")
    WAITLIST_WEBHOOK_SECRET: SecretStr = SecretStr("")
    PAYLUK_ACTIVE_KEY_ID: str = Field(default="v1", pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    PRICEPAL_MODEL_PROVIDER: Literal["disabled", "gemini", "groq"] = "gemini"
    PRICEPAL_MODEL_FALLBACK_PROVIDER: Literal["disabled", "gemini", "groq"] = "groq"
    PRICEPAL_MODEL_TURN_TIMEOUT_SECONDS: float = Field(default=30, ge=1, le=60)
    PRICEPAL_MODEL_GROQ_API_KEY: SecretStr = SecretStr("")
    PRICEPAL_MODEL_GROQ_NAME: str = Field(
        default="openai/gpt-oss-20b", pattern=r"^[a-zA-Z0-9._/-]{1,100}$"
    )
    PRICEPAL_MODEL_GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    PRICEPAL_MODEL_GROQ_MAX_OUTPUT_TOKENS: int = Field(default=1024, ge=128, le=1024)
    PRICEPAL_MODEL_GROQ_INPUT_MICROUSD_PER_MILLION: int = Field(default=170_000, ge=1)
    PRICEPAL_MODEL_GROQ_OUTPUT_MICROUSD_PER_MILLION: int = Field(default=360_000, ge=1)
    PRICEPAL_MODEL_CHAT_ENABLED: bool = False
    PRICEPAL_MODEL_NAME: str = Field(
        default="gemini-3.1-flash-lite", pattern=r"^[a-zA-Z0-9._-]{1,100}$"
    )
    PRICEPAL_MODEL_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    PRICEPAL_MODEL_API_KEY: SecretStr = SecretStr("")
    PRICEPAL_MODEL_TIMEOUT_SECONDS: float = Field(default=8, gt=0, le=30)
    PRICEPAL_MODEL_MAX_OUTPUT_TOKENS: int = Field(default=512, ge=128, le=1024)
    PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD: int = Field(default=1_000_000, ge=1)
    PRICEPAL_MODEL_MAX_CONCURRENT: int = Field(default=4, ge=1, le=1000)
    PRICEPAL_MODEL_FAILURE_LIMIT: int = Field(default=5, ge=1, le=1000)
    PRICEPAL_MODEL_FAILURE_WINDOW_SECONDS: int = Field(default=60, ge=10, le=3600)
    PRICEPAL_MODEL_RESULT_RETENTION_DAYS: int = Field(default=90, ge=7, le=365)
    PRICEPAL_MODEL_DAILY_CALLS: int = Field(default=100, ge=1, le=1_000_000)
    PRICEPAL_MODEL_GLOBAL_PER_MINUTE: int = Field(default=10, ge=1, le=10000)
    PRICEPAL_MODEL_BUYER_PER_MINUTE: int = Field(default=6, ge=1, le=1000)
    PRICEPAL_MODEL_STORE_PER_MINUTE: int = Field(default=30, ge=1, le=10000)
    PRICEPAL_MODEL_INPUT_MICROUSD_PER_MILLION: int = Field(default=250_000, ge=1)
    PRICEPAL_MODEL_OUTPUT_MICROUSD_PER_MILLION: int = Field(default=1_500_000, ge=1)
    CONVERSATION_ACTIVE_KEY_ID: str = Field(
        default="v1", pattern=r"^[a-zA-Z0-9_-]{1,32}$"
    )
    MEDIA_DRIVER: Literal["local", "s3"] = "local"
    MEDIA_ROOT: str = "/app/var/public-media"
    MEDIA_PUBLIC_ORIGIN: str = ""  # empty selects configured frontend origin
    MEDIA_PUBLIC_BUCKET: str = ""
    MEDIA_REVIEW_PRIVATE_BUCKET: str = ""
    MEDIA_S3_REGION: str = "auto"
    MEDIA_S3_ENDPOINT: str = ""
    MEDIA_S3_ACCESS_KEY: SecretStr = SecretStr("")
    MEDIA_S3_SECRET_KEY: SecretStr = SecretStr("")
    DISPUTE_COVERAGE_ENABLED: bool = True
    DISPUTE_PHOTO_MAX_BYTES: int = Field(default=3145728, ge=1024, le=3145728)
    DISPUTE_PHOTO_MAX_PIXELS: int = Field(default=12000000, ge=10000, le=16000000)
    DISPUTE_PHOTOS_PER_CASE: int = Field(default=8, ge=1, le=8)
    DISPUTE_PHOTOS_PER_ORDER: int = Field(default=16, ge=1, le=16)
    MEDIA_TRANSFORM_CONCURRENCY: int = Field(default=1, ge=1, le=4)
    MEDIA_TRANSFORM_WAIT_SECONDS: float = Field(default=0, ge=0, le=5)
    MEDIA_MAX_BYTES: int = Field(default=8388608, ge=1024, le=16777216)
    MEDIA_MAX_PIXELS: int = Field(default=16000000, ge=10000, le=40000000)
    MEDIA_CACHE_SECONDS: int = Field(default=300, ge=0, le=3600)
    SERVICE_CA_FILE: str | None = None
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    PAYSTACK_SECRET_KEY: SecretStr = SecretStr("")
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: SecretStr = SecretStr("")
    GOOGLE_REDIRECT_URI: str = ""
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USER: str = ""
    SMTP_FROM: str = ""
    SMTP_PASS: SecretStr = SecretStr("")
    SMTP_SECURITY: Literal["tls", "starttls", "none"] = "starttls"
    R2_ACCESS_KEY_ID: SecretStr = SecretStr("")
    R2_SECRET_ACCESS_KEY: SecretStr = SecretStr("")
    R2_ENDPOINT_URL: str = ""
    STORAGE_REGION: str = "auto"
    R2_BUCKET_NAME_PRODUCT: str = ""
    R2_BUCKET_NAME_LOGO: str = ""
    R2_BUCKET_NAME_PROFILE: str = ""
    R2_PUBLIC_URL_PRODUCT: str = ""
    R2_PUBLIC_URL_LOGO: str = ""
    R2_PUBLIC_URL_PROFILE: str = ""

    SUPPORT_MFA_ENCRYPTION_KEYS: SecretStr = SecretStr("{}")
    SUPPORT_MFA_ACTIVE_KEY_ID: str = "v1"
    SUPPORT_MFA_TTL_SECONDS: int = Field(default=900, ge=60, le=3600)

    TELEMETRY_ENABLED: bool = False
    OTEL_SERVICE_NAME: Literal[
        "martsplaza-api",
        "martsplaza-worker",
        "martsplaza-dispatcher",
        "martsplaza-indexer",
    ] = "martsplaza-api"
    OTEL_EXPORTER_OTLP_ENDPOINT: str = "http://localhost:4318"
    OTEL_EXPORTER_OTLP_HEADERS: SecretStr = SecretStr("")
    OTEL_EXPORTER_OTLP_CERTIFICATE: str | None = None
    OTEL_EXPORT_TIMEOUT_SECONDS: float = Field(default=2, gt=0, le=10)
    OTEL_EXPORT_QUEUE_SIZE: int = Field(default=256, ge=16, le=4096)
    OTEL_TRACE_SAMPLE_RATIO: float = Field(default=0.1, ge=0, le=1)
    OTEL_METRIC_INTERVAL_SECONDS: int = Field(default=15, ge=5, le=300)
    FINANCE_METRICS_QUERY_TIMEOUT_MS: int = Field(default=1000, ge=50, le=10000)
    SERVICE_VERSION: str = Field(
        default="development", pattern=r"^[a-zA-Z0-9_.-]{1,64}$"
    )

    @field_validator("MEDIA_PUBLIC_ORIGIN", "MEDIA_S3_ENDPOINT")
    @classmethod
    def media_origin(cls, value):
        if value:
            cls.web_url(value)
            parsed = urlsplit(value)
            if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
                raise ValueError(
                    "Media endpoints must be origins without paths or query"
                )
        return value.rstrip("/")

    @model_validator(mode="after")
    def shipping_configuration(self):
        if self.SHIPPING_ENABLED:
            from api.infrastructure.shipbubble import ShipbubbleConfig
            from api.modules.shipping.crypto import keys
            from zoneinfo import ZoneInfo

            if self.SHIPPING_PROVIDER != "shipbubble":
                raise ValueError("Select an available shipping provider")
            ShipbubbleConfig(
                self.SHIPBUBBLE_API_KEY.get_secret_value(), self.SHIPBUBBLE_API_BASE_URL
            )
            keys(self)
            ZoneInfo(self.SHIPPING_TIMEZONE)
            if any(
                not value.strip()
                for value in self.SHIPPING_ALLOWED_CITIES + self.SHIPPING_ALLOWED_STATES
            ):
                raise ValueError(
                    "Shipping coverage restrictions cannot contain blank names"
                )
        return self

    @model_validator(mode="after")
    def payluk_staging_configuration(self):
        if self.PAYLUK_SANDBOX_CHECKOUT_ENABLED and not (
            self.PAYLUK_STAGING_ONBOARDING_ENABLED
            and self.PAYLUK_STAGING_WEBHOOK_ENABLED
            and self.PAYLUK_STAGING_CAPTURE_ENABLED
            and self.PAYLUK_STAGING_APPLY_ENABLED
            and self.PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED
        ):
            raise ValueError(
                "Sandbox checkout requires onboarding, webhook, capture, application and settlement monitoring"
            )
        if (
            self.PAYLUK_CHECKOUT_WIDGET_URL
            != "https://checkout.payluk.ng/escrow-checkout.min.js"
        ):
            raise ValueError("Use the official Payluk checkout widget URL")
        if (
            self.PAYLUK_STAGING_SELLER_BANK_ENABLED
            and not self.PAYLUK_STAGING_RECONCILIATION_ENABLED
        ):
            raise ValueError("Seller bank setup requires staging reconciliation")
        if (
            self.PAYLUK_STAGING_BUYER_WALLET_ENABLED
            and not self.PAYLUK_STAGING_CAPTURE_ENABLED
        ):
            raise ValueError("Buyer wallet requires staging capture verification")
        if (
            self.PAYLUK_STAGING_REVIEW_ENABLED
            and not self.PAYLUK_STAGING_CAPTURE_ENABLED
        ):
            raise ValueError("Payluk staging review requires capture verification")
        if (
            self.PAYLUK_STAGING_APPLY_ENABLED
            and not self.PAYLUK_STAGING_CAPTURE_ENABLED
        ):
            raise ValueError("Payluk staging application requires capture verification")
        if (
            self.PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED
            and not self.PAYLUK_STAGING_CAPTURE_ENABLED
        ):
            raise ValueError("Settlement polling requires staging capture verification")
        if (
            self.PAYLUK_STAGING_COMMISSION_POLL_ENABLED
            and not self.PAYLUK_STAGING_APPLY_ENABLED
        ):
            raise ValueError("Commission polling requires staging application")
        if (
            self.PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS
            < self.PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS
            + self.PAYLUK_VERIFICATION_TIMEOUT_SECONDS
        ):
            raise ValueError(
                "Commission freshness must cover the poll interval and read timeout"
            )
        operational = (
            self.PAYLUK_STAGING_ONBOARDING_ENABLED
            or self.PAYLUK_STAGING_WEBHOOK_ENABLED
            or self.PAYLUK_STAGING_RECONCILIATION_ENABLED
            or self.PAYLUK_STAGING_CAPTURE_ENABLED
        )
        if self.PAYLUK_STAGING_CAPTURE_ENABLED and (
            not self.PAYLUK_STAGING_RECONCILIATION_ENABLED
            or self.PAYLUK_VERIFICATION_MAX_ATTEMPTS < 2
            or self.PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS
            < self.PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS
            or self.PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS
            < self.PAYLUK_API_MIN_INTERVAL_SECONDS
            + 2 * self.PAYLUK_VERIFICATION_TIMEOUT_SECONDS
        ):
            raise ValueError(
                "Payluk capture requires reconciliation, at least two reads and a feasible snapshot freshness window"
            )
        discovery = self.PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED
        if discovery and operational:
            raise ValueError(
                "Payluk discovery must run without operational integration flags"
            )
        if operational or discovery:
            from api.infrastructure.payluk import PaylukConfig, StagingConfig

            if operational and self.PAYLUK_MERCHANT_ID <= 0:
                raise ValueError("Payluk requires a configured merchant scope")
            (StagingConfig if discovery else PaylukConfig)(
                self.PAYLUK_SECRET_KEY.get_secret_value(),
                self.PAYLUK_PUBLIC_KEY.get_secret_value(),
                self.PAYLUK_API_BASE_URL,
                self.PAYLUK_CHECKOUT_BASE_URL,
            )
            if (
                self.PAYLUK_STAGING_ONBOARDING_ENABLED
                or self.PAYLUK_STAGING_CAPTURE_ENABLED
                or self.PAYLUK_STAGING_SELLER_BANK_ENABLED
            ) and len(self.PAYLUK_PROFILE_BINDING_KEY.get_secret_value()) < 32:
                raise ValueError("Payluk profile binding key is required")
            from api.infrastructure.payluk_crypto import keyring

            keyring(self)
        return self

    @model_validator(mode="after")
    def distinct_job_queues(self):
        names = [self.TASK_QUEUE, self.DEAD_LETTER_QUEUE]
        for suffix in (
            self.DIALOGUE_QUEUE_SUFFIX,
            self.NOTIFICATION_QUEUE_SUFFIX,
            self.SEARCH_QUEUE_SUFFIX,
        ):
            names.append(self.TASK_QUEUE + "." + suffix)
        if len(set(names)) != len(names) or any(
            len(name.encode()) > 255 for name in names
        ):
            raise ValueError(
                "Job queues must have distinct names of at most 255 UTF-8 bytes"
            )
        return self

    @model_validator(mode="after")
    def model_configuration(self):
        endpoint = urlsplit(self.PRICEPAL_MODEL_GROQ_BASE_URL)
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("Groq endpoint must be HTTPS without embedded credentials")
        endpoint = urlsplit(self.PRICEPAL_MODEL_BASE_URL)
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError(
                "Model endpoint must be HTTPS without embedded credentials"
            )
        return self

    @model_validator(mode="after")
    def media_storage(self):
        keyring = self.CONVERSATION_ENCRYPTION_KEYS.get_secret_value()
        if keyring:
            try:
                keys = json.loads(keyring)
                valid = (
                    isinstance(keys, dict)
                    and 1 <= len(keys) <= 16
                    and self.CONVERSATION_ACTIVE_KEY_ID in keys
                )
                valid = valid and all(
                    re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name)
                    and len(base64.b64decode(raw, validate=True)) == 32
                    for name, raw in keys.items()
                )
            except (ValueError, TypeError, AttributeError):
                valid = False
            if not valid:
                raise ValueError(
                    "Conversation key ring must contain valid named 32-byte keys and the active key"
                )
        elif self.ENVIRONMENT == "production":
            raise ValueError(
                "Production requires dedicated conversation encryption keys"
            )
        if self.MEDIA_DRIVER == "s3" and not self.MEDIA_PUBLIC_BUCKET:
            raise ValueError("Public media requires a dedicated public bucket")
        return self

    @field_validator("OTEL_EXPORTER_OTLP_ENDPOINT")
    @classmethod
    def telemetry_endpoint(cls, value):
        cls.web_url(value)
        parsed = urlsplit(value)
        if parsed.query or parsed.fragment:
            raise ValueError("Telemetry endpoint must not contain query or fragment")
        return value.rstrip("/")

    @field_validator("SECRET_KEY")
    @classmethod
    def signing_key(cls, value):
        if len(value.get_secret_value()) < 32:
            raise ValueError("Signing key must contain at least 32 characters")
        return value

    @field_validator("REDIS_URL", "BROKER_URL", "SEARCH_URL")
    @classmethod
    def service_url(cls, value, info):
        raw = value.get_secret_value()
        if not raw:
            return value
        schemes = {
            "REDIS_URL": {"redis", "rediss"},
            "BROKER_URL": {"amqp", "amqps"},
            "SEARCH_URL": {"http", "https"},
        }
        try:
            parsed = urlsplit(raw)
            valid = (
                parsed.scheme in schemes[info.field_name]
                and parsed.hostname
                and not parsed.fragment
            )
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                valid = False
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Invalid service URL")
        return value

    @field_validator(
        "FRONTEND_URL",
        "PAYSTACK_BASE_URL",
        "R2_ENDPOINT_URL",
        "GOOGLE_REDIRECT_URI",
        "R2_PUBLIC_URL_PRODUCT",
        "R2_PUBLIC_URL_LOGO",
        "R2_PUBLIC_URL_PROFILE",
    )
    @classmethod
    def web_url(cls, value):
        if value:
            try:
                u = urlsplit(value)
                valid = (
                    u.scheme in {"http", "https"}
                    and u.hostname
                    and not u.username
                    and not u.password
                )
                _ = u.port
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("Expected HTTP(S) URL without embedded credentials")
        return value

    @field_validator("CORS_ORIGINS")
    @classmethod
    def origins(cls, values):
        for value in values:
            cls.web_url(value)
            p = urlsplit(value)
            if not p.hostname or p.path not in {"", "/"} or p.query or p.fragment:
                raise ValueError(
                    "CORS requires explicit origins without paths or wildcards"
                )
        return values

    @model_validator(mode="after")
    def payout_timeouts(self):
        if self.IO_TIMEOUT_SECONDS >= self.NOTIFICATION_PUSH_LEASE_SECONDS:
            raise ValueError("Notification push lease must exceed the I/O timeout")
        if self.IO_TIMEOUT_SECONDS >= self.NOTIFICATION_EMAIL_LEASE_SECONDS:
            raise ValueError("Notification email lease must exceed the I/O timeout")
        if self.PAYOUT_IO_TIMEOUT_SECONDS >= self.PAYOUT_EXECUTION_LEASE_SECONDS:
            raise ValueError(
                "Payout I/O timeout must be shorter than its execution lease"
            )
        return self

    @model_validator(mode="after")
    def deployment_security(self):
        if self.SMTP_SECURITY == "none" and self.ENVIRONMENT == "production":
            raise ValueError("Production SMTP requires TLS")
        if not self.DB_PASSWORD.get_secret_value():
            raise ValueError("Database password is required")
        if self.ENVIRONMENT == "production":
            if self.DEBUG or self.DB_SSLMODE != "verify-full":
                raise ValueError(
                    "Production requires debug disabled and verified database TLS"
                )
            urls = [
                (self.FRONTEND_URL, "https"),
                (self.REDIS_URL.get_secret_value(), "rediss"),
                (self.BROKER_URL.get_secret_value(), "amqps"),
                (self.SEARCH_URL.get_secret_value(), "https"),
            ]
            if (
                self.TELEMETRY_ENABLED
                and urlsplit(self.OTEL_EXPORTER_OTLP_ENDPOINT).scheme != "https"
            ):
                raise ValueError("Production telemetry requires HTTPS")
            for raw, scheme in urls:
                if raw and urlsplit(raw).scheme != scheme:
                    raise ValueError(
                        "Production requires verified TLS service endpoints"
                    )
            for raw in [
                self.PAYSTACK_BASE_URL,
                self.R2_ENDPOINT_URL,
                self.GOOGLE_REDIRECT_URI,
                self.MEDIA_PUBLIC_ORIGIN,
                self.MEDIA_S3_ENDPOINT,
                *self.R2_PUBLIC_URL_PREFIX.values(),
            ]:
                if raw and urlsplit(raw).scheme != "https":
                    raise ValueError("Production integration URLs require HTTPS")
            if not self.REDIS_URL.get_secret_value() and not self.REDIS_TLS:
                raise ValueError("Production requires Redis TLS")
            if any(urlsplit(v).scheme != "https" for v in self.CORS_ORIGINS):
                raise ValueError("Production browser origins require HTTPS")
        return self

    @property
    def DATABASE_URL(self):
        # URL.create correctly escapes reserved characters in credentials.
        query = {
            "sslmode": self.DB_SSLMODE,
            "connect_timeout": str(self.DB_CONNECT_TIMEOUT),
        }
        if self.DB_SSLROOTCERT:
            query["sslrootcert"] = self.DB_SSLROOTCERT
        return URL.create(
            "postgresql+psycopg2",
            username=self.DB_USER,
            password=self.DB_PASSWORD.get_secret_value(),
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query=query,
        ).render_as_string(hide_password=False)

    @property
    def R2_BUCKET_NAME(self):
        return {
            "product": self.R2_BUCKET_NAME_PRODUCT,
            "logo": self.R2_BUCKET_NAME_LOGO,
            "profile": self.R2_BUCKET_NAME_PROFILE,
        }

    @property
    def R2_PUBLIC_URL_PREFIX(self):
        return {
            "product": self.R2_PUBLIC_URL_PRODUCT,
            "logo": self.R2_PUBLIC_URL_LOGO,
            "profile": self.R2_PUBLIC_URL_PROFILE,
        }

    def public_browser_config(self):
        """Explicit allowlist; never serialize server configuration to the browser."""
        return {
            "frontend_url": self.FRONTEND_URL,
            "google_client_id": self.GOOGLE_CLIENT_ID,
        }


def load_settings(**kwargs):
    # Validation exceptions normally include inputs via errors()/repr. Never expose
    # them from startup; report field paths and error types only.
    from pydantic import ValidationError
    from pydantic_settings import SettingsError

    try:
        return Settings(**kwargs)
    except ValidationError as exc:
        fields = ", ".join(
            ".".join(map(str, e["loc"])) or "configuration"
            for e in exc.errors(include_input=False, include_context=False)
        )
        raise RuntimeError(f"Invalid configuration fields: {fields}") from None
    except SettingsError:
        raise RuntimeError("Invalid environment configuration encoding") from None
