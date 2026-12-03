"""Synthetic test configuration; never inherit developer provider credentials."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit


def test_search_url(source):
    value = source.get("TEST_SEARCH_URL", "http://127.0.0.1:9200")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(
            "Verification search must use a credential-free loopback endpoint"
        )
    return value


def isolated_environment(source):
    test_search_url(source)
    host = source.get("TEST_DB_HOST", "127.0.0.1")
    redis_url = source.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
    try:
        parsed = urlsplit(redis_url)
        valid = (
            parsed.scheme == "redis"
            and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            and parsed.path == "/15"
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        valid = False
    if host not in {"127.0.0.1", "localhost", "::1"} or not valid:
        raise RuntimeError(
            "Verification requires loopback PostgreSQL and dedicated Redis database 15"
        )
    broker_url = source.get("TEST_BROKER_URL", "")
    if broker_url:
        try:
            broker = urlsplit(broker_url)
            safe_broker = (
                broker.scheme == "amqp"
                and broker.hostname in {"127.0.0.1", "localhost", "::1"}
                and broker.path == "/martsplaza_verify"
                and not broker.query
                and not broker.fragment
            )
        except ValueError:
            safe_broker = False
        if not safe_broker:
            raise RuntimeError(
                "Verification requires loopback AMQP and the dedicated test vhost"
            )
    return {
        "ENVIRONMENT": "test",
        "TELEMETRY_ENABLED": "false",
        "OTEL_EXPORTER_OTLP_HEADERS": "",
        "DB_HOST": host,
        "DB_PORT": source.get("TEST_DB_PORT", "5432"),
        "DB_NAME": "backend_verify",
        "DB_USER": source.get("TEST_DB_USER", "backend"),
        "DB_PASSWORD": source.get("TEST_DB_PASSWORD", "backend_local"),
        "DB_SSLMODE": "disable",
        "SECRET_KEY": "synthetic-verification-only-signing-key-not-for-deployment",
        "JWT_SECRET": "",
        "REDIS_URL": redis_url,
        "REDIS_PASSWORD": "",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "GOOGLE_REDIRECT_URI": "",
        "PAYSTACK_SECRET_KEY": "",
        "PAYLUK_SECRET_KEY": "",
        "SHIPBUBBLE_API_KEY": "",
        "SHIPPING_PROVIDER": "disabled",
        "SHIPPING_ENABLED": "false",
        "SHIPPING_SANDBOX_ENABLED": "false",
        "SHIPPING_BOOKING_ENABLED": "false",
        "SHIPPING_TRACKING_ENABLED": "false",
        "SHIPPING_WEBHOOK_ENABLED": "false",
        "SHIPPING_ENCRYPTION_KEYS": "{}",
        "PAYLUK_SANDBOX_CHECKOUT_ENABLED": "false",
        "PAYLUK_PUBLIC_KEY": "",
        "PAYLUK_API_BASE_URL": "https://staging.api.payluk.ng",
        "PAYLUK_CHECKOUT_BASE_URL": "https://staging.live.payluk.ng",
        "PAYLUK_MERCHANT_ID": "0",
        "PAYLUK_STAGING_ONBOARDING_ENABLED": "false",
        "PAYLUK_STAGING_WEBHOOK_ENABLED": "false",
        "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED": "false",
        "PAYLUK_STAGING_RECONCILIATION_ENABLED": "false",
        "PAYLUK_STAGING_BUYER_WALLET_ENABLED": "false",
        "PAYLUK_STAGING_SELLER_BANK_ENABLED": "false",
        "PAYLUK_STAGING_REVIEW_ENABLED": "false",
        "PAYLUK_REVIEW_MAX_REVERIFICATIONS": "3",
        "PAYLUK_STAGING_APPLY_ENABLED": "false",
        "PAYLUK_STAGING_CAPTURE_ENABLED": "false",
        "PAYLUK_STAGING_SETTLEMENT_POLL_ENABLED": "false",
        "PAYLUK_STAGING_COMMISSION_POLL_ENABLED": "false",
        "PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS": "900",
        "PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS": "3600",
        "PAYLUK_COMMISSION_POLL_WINDOW_SECONDS": "2592000",
        "PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS": "120",
        "PAYLUK_PROFILE_BINDING_KEY": "",
        "PAYLUK_ENCRYPTION_KEYS": "{}",
        "PAYLUK_ACTIVE_KEY_ID": "v1",
        "PRICEPAL_MODEL_PROVIDER": "disabled",
        "PRICEPAL_MODEL_CHAT_ENABLED": "false",
        "PRICEPAL_MODEL_API_KEY": "",
        "PRICEPAL_MODEL_GROQ_API_KEY": "",
        "R2_ACCESS_KEY_ID": "",
        "R2_SECRET_ACCESS_KEY": "",
        "R2_ENDPOINT_URL": "",
        "SMTP_HOST": "127.0.0.1",
        "SMTP_FROM": "",
        "SMTP_SECURITY": "starttls",
        "SMTP_USER": "",
        "SMTP_PASS": "",
        "BROKER_URL": broker_url,
        "WEB_PUSH_DELIVERY_ENABLED": "false",
        "WEB_PUSH_VAPID_PRIVATE_KEY": "",
        "WEB_PUSH_VAPID_SUBJECT": "",
        "WEB_PUSH_REGISTRATION_ENABLED": "false",
        "WEB_PUSH_VAPID_PUBLIC_KEY": "",
        "WEB_PUSH_ENCRYPTION_KEYS": "{}",
        "WEB_PUSH_ACTIVE_KEY_ID": "v1",
        "WEB_PUSH_ALLOWED_HOSTS": '["fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com"]',
        "CONVERSATION_ENCRYPTION_KEYS": '{"v1":"MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="}',
        "CONVERSATION_ACTIVE_KEY_ID": "v1",
        "SUPPORT_MFA_ENCRYPTION_KEYS": "{}",
        "SUPPORT_MFA_ACTIVE_KEY_ID": "v1",
        "SUPPORT_MFA_TTL_SECONDS": "900",
        "MEDIA_DRIVER": "local",
        "MEDIA_ROOT": "/tmp/martsplaza-verification-media",
        "MEDIA_PUBLIC_ORIGIN": "",
        "MEDIA_S3_ENDPOINT": "",
        "MEDIA_S3_ACCESS_KEY": "",
        "MEDIA_S3_SECRET_KEY": "",
        "MEDIA_PUBLIC_BUCKET": "",
        "SEARCH_URL": "",
        "SEARCH_API_KEY": "",
    }


class ControlledClock:
    def __init__(self):
        self.current = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def now(self):
        return self.current

    def advance(self, *, seconds=0):
        self.current += timedelta(seconds=seconds)
        return self.current
