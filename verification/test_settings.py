"""Configuration failures must be safe before any provider/network use."""

import json
import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url
from api.infrastructure.settings import Settings, load_settings
from api.infrastructure.contracts import (
    ProviderCapabilities,
    CapabilityUnavailable,
    require_marketplace_funds,
)
from api.infrastructure.clients import create_redis_client


@pytest.fixture
def config(monkeypatch):
    # Remove inherited application settings; never read the developer's .env.
    import os

    for name in list(os.environ):
        if name in Settings.model_fields or name.startswith("REDIS_CLOUD_"):
            monkeypatch.delenv(name)
    return dict(
        _env_file=None,
        DB_HOST="localhost",
        DB_USER="test",
        DB_PASSWORD="only-test-p@ss:/#",
        DB_NAME="isolated",
        SECRET_KEY="test-signing-key-" * 3,
    )


def test_database_escaping_and_secrets(config):
    settings = Settings(**config)
    assert make_url(settings.DATABASE_URL).password == config["DB_PASSWORD"]
    for output in (
        repr(settings),
        settings.model_dump_json(),
        json.dumps(settings.public_browser_config()),
    ):
        assert config["DB_PASSWORD"] not in output
        assert config["SECRET_KEY"] not in output
    assert set(settings.public_browser_config()) == {"frontend_url", "google_client_id"}


@pytest.mark.parametrize(
    "override",
    [
        dict(DB_PORT=0),
        dict(DB_PORT=65536),
        dict(IO_TIMEOUT_SECONDS=0),
        dict(IO_RETRY_ATTEMPTS=11),
        dict(SECRET_KEY="short"),
        dict(SEARCH_INDEX="Bad Index"),
        dict(REDIS_URL="http://localhost"),
        dict(REDIS_URL="redis://localhost:99999"),
        dict(BROKER_URL="redis://localhost"),
        dict(SEARCH_URL="ftp://localhost"),
        dict(PRICEPAL_MODEL_BASE_URL="http://model.example"),
        dict(PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD=0),
        dict(PRICEPAL_MODEL_MAX_CONCURRENT=0),
        dict(PRICEPAL_MODEL_FAILURE_LIMIT=0),
        dict(PRICEPAL_MODEL_FAILURE_WINDOW_SECONDS=1),
        dict(PRICEPAL_MODEL_RESULT_RETENTION_DAYS=1),
        dict(CORS_ORIGINS=["*"]),
        dict(CORS_ORIGINS=["https://example.com/path"]),
    ],
)
def test_invalid_configuration(config, override):
    with pytest.raises(ValidationError):
        Settings(**(config | override))


def test_missing_configuration_is_safe(config):
    config.pop("SECRET_KEY")
    with pytest.raises(RuntimeError, match="SECRET_KEY") as error:
        load_settings(**config)
    assert config["DB_PASSWORD"] not in str(error.value)


def payluk_values():
    import base64

    return {
        "PAYLUK_MERCHANT_ID": 42,
        "PAYLUK_SECRET_KEY": "sk_test_synthetic",
        "PAYLUK_PUBLIC_KEY": "pk_test_synthetic",
        "PAYLUK_STAGING_WEBHOOK_ENABLED": True,
        "PAYLUK_ENCRYPTION_KEYS": json.dumps({"v1": base64.b64encode(b"1" * 32).decode()}),
    }


def test_payluk_staging_keys_are_private_and_disabled_by_default(config):
    defaults = Settings(**config)
    assert not defaults.PAYLUK_STAGING_WEBHOOK_ENABLED
    assert not defaults.PAYLUK_STAGING_ONBOARDING_ENABLED
    configured = Settings(**(config | payluk_values()))
    assert "sk_test_synthetic" not in configured.model_dump_json()
    assert "sk_test_synthetic" not in repr(configured)
    assert "PAYLUK" not in json.dumps(configured.public_browser_config())


@pytest.mark.parametrize("override", [
    {"ENVIRONMENT": "production"}, {"PAYLUK_MERCHANT_ID": 0},
    {"PAYLUK_MERCHANT_ID": 9223372036854775808},
    {"PAYLUK_API_BASE_URL": "https://api.payluk.ng"},
    {"PAYLUK_SECRET_KEY": "sk_live_synthetic"},
    {"PAYLUK_ENCRYPTION_KEYS": "{}"},
    {"PAYLUK_ENCRYPTION_KEYS": '{"v1":"invalid"}'},
    {"PAYLUK_ACTIVE_KEY_ID": "missing"},
    {"PAYLUK_STAGING_ONBOARDING_ENABLED": True, "PAYLUK_PROFILE_BINDING_KEY": "short"},
])
def test_enabled_payluk_rejects_incomplete_or_production_configuration(config, override):
    with pytest.raises(ValidationError):
        Settings(**(config | payluk_values() | override))


def test_malformed_secret_url_does_not_leak(config):
    secret = "rediss://private-user:private-password@localhost:invalid"
    with pytest.raises(RuntimeError) as error:
        load_settings(**(config | dict(REDIS_URL=secret)))
    assert "private-password" not in str(error.value)
    assert error.value.__suppress_context__


def test_environment_precedence(config, monkeypatch):
    monkeypatch.setenv("DB_HOST", "managed-db")
    config.pop("DB_HOST")
    assert Settings(**config).DB_HOST == "managed-db"


def test_production_rejects_insecure_defaults(config):
    with pytest.raises(ValidationError):
        Settings(**(config | dict(ENVIRONMENT="production")))
    secure = dict(
        CONVERSATION_ENCRYPTION_KEYS='{"v1":"MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="}',
        ENVIRONMENT="production",
        DB_SSLMODE="verify-full",
        REDIS_URL="rediss://cache.example:6380/0",
        FRONTEND_URL="https://martsplaza.example",
        CORS_ORIGINS=["https://martsplaza.example"],
    )
    Settings(**(config | secure))
    with pytest.raises(ValidationError, match="Production SMTP requires TLS"):
        Settings(**(config | secure | dict(SMTP_SECURITY="none")))
    with pytest.raises(ValidationError):
        Settings(**(config | secure | dict(BROKER_URL="amqp://broker.example")))


def test_redis_factory_preserves_host_db_and_tls(config):
    settings = Settings(
        **(config | dict(REDIS_URL="rediss://user:pass@managed-cache:6380/4"))
    )
    client = create_redis_client(settings)
    options = client.connection_pool.connection_kwargs
    assert options["host"] == "managed-cache" and options["db"] == 4
    assert (
        options["ssl_cert_reqs"] == "required" and options["ssl_check_hostname"] is True
    )
    assert options["socket_timeout"] == settings.IO_TIMEOUT_SECONDS


def test_unsupported_custody_cannot_silently_fallback():
    from types import SimpleNamespace

    provider = SimpleNamespace(
        capabilities=ProviderCapabilities(
            "gateway-only", frozenset({"initialize", "verify"})
        )
    )
    with pytest.raises(CapabilityUnavailable):
        require_marketplace_funds(provider)
    provider.capabilities = ProviderCapabilities(
        "validated-partner-test-double",
        frozenset(
            {"partner_custody", "item_level_holds", "idempotency", "reconciliation"}
        ),
    )
    require_marketplace_funds(provider)


def test_production_rejects_plain_http_integration(config):
    with pytest.raises(ValidationError):
        Settings(
            **(
                config
                | dict(
                    ENVIRONMENT="production",
                    DB_SSLMODE="verify-full",
                    REDIS_TLS=True,
                    FRONTEND_URL="https://example.com",
                    CORS_ORIGINS=["https://example.com"],
                    R2_ENDPOINT_URL="http://storage.example",
                )
            )
        )


def test_tls_query_parameters_are_applied(config):
    settings = Settings(
        **(config | dict(DB_SSLMODE="verify-full", DB_SSLROOTCERT="/run/certs/db.pem"))
    )
    assert make_url(settings.DATABASE_URL).query["sslrootcert"] == "/run/certs/db.pem"


def test_amqp_tls_requires_certificate_and_hostname_verification(config):
    import ssl
    from api.infrastructure.jobs.broker import tls_options

    settings = Settings(**(config | dict(BROKER_URL="amqps://broker.example/vhost")))
    options = tls_options(settings)
    assert options["cert_reqs"] == ssl.CERT_REQUIRED
    assert options["server_hostname"] == "broker.example"


def test_selected_model_without_key_is_safe_and_unavailable(config):
    from api.modules.dialogue.provider import configured_adapter, configured_limits
    from api.modules.dialogue.adapter import Disabled
    settings = Settings(**(config | {"PRICEPAL_MODEL_PROVIDER":"gemini", "PRICEPAL_MODEL_API_KEY":""}))
    assert isinstance(configured_adapter(settings, None), Disabled)
    assert configured_limits(settings).model == 'gemini-3.1-flash-lite'


def test_payluk_discovery_allows_unknown_scope_but_requires_private_test_config(config):
    import base64, json
    values=config | dict(PAYLUK_MERCHANT_ID=0, PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED=True,
        PAYLUK_SECRET_KEY="sk_test_synthetic",PAYLUK_PUBLIC_KEY="pk_test_synthetic",
        PAYLUK_ENCRYPTION_KEYS=json.dumps({"v1":base64.b64encode(b"1"*32).decode()}))
    assert Settings(**values).PAYLUK_MERCHANT_ID == 0
    for changes in [dict(PAYLUK_STAGING_WEBHOOK_ENABLED=True),dict(PAYLUK_STAGING_RECONCILIATION_ENABLED=True),dict(PAYLUK_STAGING_ONBOARDING_ENABLED=True),dict(PAYLUK_SECRET_KEY="sk_live_synthetic"),dict(PAYLUK_ENCRYPTION_KEYS="{}"),dict(ENVIRONMENT="production")]:
        with pytest.raises(ValidationError):
            Settings(**(values | changes))


def test_capture_requires_reconciliation_and_feasible_snapshot_window(config):
    import base64
    values=config | dict(PAYLUK_MERCHANT_ID=42,PAYLUK_SECRET_KEY='sk_test_synthetic',PAYLUK_PUBLIC_KEY='pk_test_synthetic',
        PAYLUK_ENCRYPTION_KEYS=json.dumps({'v1':base64.b64encode(b'1'*32).decode()}),PAYLUK_PROFILE_BINDING_KEY='synthetic-capture-profile-binding-key-only',PAYLUK_STAGING_CAPTURE_ENABLED=True)
    with pytest.raises(ValidationError):Settings(**values)
    values['PAYLUK_STAGING_RECONCILIATION_ENABLED']=True
    assert Settings(**values).PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS==120
    with pytest.raises(ValidationError):Settings(**(values | {'PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS':30}))
    with pytest.raises(ValidationError):Settings(**(values | {'PAYLUK_VERIFICATION_MAX_ATTEMPTS':1}))
    with pytest.raises(ValidationError):Settings(**(values | {'PAYLUK_PROFILE_BINDING_KEY':''}))


def test_commission_polling_is_off_by_default(config):
    value = Settings(**config)
    assert not value.PAYLUK_STAGING_COMMISSION_POLL_ENABLED
    assert value.PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS == 900
    assert value.PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS == 3600


def test_commission_polling_requires_staging_application(config):
    with pytest.raises(ValidationError, match="Commission polling requires staging application"):
        Settings(**config, PAYLUK_STAGING_COMMISSION_POLL_ENABLED=True)


def test_commission_polling_rejects_impossible_freshness(config):
    with pytest.raises(ValidationError, match="Commission freshness"):
        Settings(**config, PAYLUK_COMMISSION_POLL_INTERVAL_SECONDS=900,
                 PAYLUK_COMMISSION_POLL_MAX_STALENESS_SECONDS=900)
