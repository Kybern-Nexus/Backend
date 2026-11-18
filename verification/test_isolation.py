import pytest
from verification.isolation import isolated_environment


@pytest.mark.parametrize(
    "override",
    [
        {"TEST_DB_HOST": "production.example"},
        {"TEST_REDIS_URL": "redis://localhost:6379/0"},
        {"TEST_REDIS_URL": "redis://remote.example:6379/15"},
        {"TEST_REDIS_URL": "redis://localhost:6379/15?db=0"},
    ],
)
def test_unsafe_targets_rejected(override):
    with pytest.raises(RuntimeError):
        isolated_environment(override)


def test_developer_credentials_not_inherited():
    env = isolated_environment(
        {
            "DB_NAME": "production",
            "DB_PASSWORD": "private",
            "PAYSTACK_SECRET_KEY": "private",
            "PAYLUK_SECRET_KEY": "private",
            "PAYLUK_PUBLIC_KEY": "private",
            "PAYLUK_STAGING_CAPTURE_ENABLED": "true",
            "PAYLUK_STAGING_COMMISSION_POLL_ENABLED": "true",
            "PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS": "600",
            "R2_SECRET_ACCESS_KEY": "private",
        }
    )
    assert env["DB_NAME"] == "backend_verify"
    assert "private" not in env.values()
    assert env["ENVIRONMENT"] == "test"
    assert env["PAYLUK_SECRET_KEY"] == env["PAYLUK_PUBLIC_KEY"] == ""
    assert env["PAYLUK_STAGING_CAPTURE_ENABLED"] == "false"
    assert env["PAYLUK_STAGING_COMMISSION_POLL_ENABLED"] == "false"
    assert env["PAYLUK_CAPTURE_SNAPSHOT_MAX_AGE_SECONDS"] == "120"


def test_clock_can_cross_deadline_without_sleep(controlled_clock):
    from datetime import timedelta

    expiry = controlled_clock.now() + timedelta(hours=24)
    controlled_clock.advance(seconds=86400)
    assert controlled_clock.now() == expiry
    controlled_clock.advance(seconds=1)
    assert controlled_clock.now() > expiry


@pytest.mark.parametrize(
    "url",
    [
        "amqp://localhost/",
        "amqp://remote.example/martsplaza_verify",
        "amqp://localhost/martsplaza_verify?other=true",
    ],
)
def test_unsafe_broker_targets_rejected(url):
    with pytest.raises(RuntimeError):
        isolated_environment({"TEST_BROKER_URL": url})
