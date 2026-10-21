"""Apply synthetic settings before application modules are collected."""

import os
import pytest
from verification.isolation import isolated_environment, ControlledClock

# Explicit values take precedence over the developer dotenv file. No live provider keys.
os.environ.update(isolated_environment(os.environ))


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "broker: requires isolated RabbitMQ and worker process"
    )
    config.addinivalue_line(
        "markers", "integration: requires isolated PostgreSQL and Redis"
    )


def pytest_collection_modifyitems(items):
    for item in items:
        if (
            item.get_closest_marker("broker")
            and os.environ.get("MARTSPLAZA_BROKER_TESTS") != "1"
        ):
            item.add_marker(
                pytest.mark.skip(
                    reason="Opt in with --broker and isolated TEST_BROKER_URL"
                )
            )
        if item.path.name == "test_local_database.py" or item.get_closest_marker(
            "integration"
        ):
            item.add_marker(pytest.mark.integration)
            if os.environ.get("MARTSPLAZA_INTEGRATION_TESTS") != "1":
                item.add_marker(
                    pytest.mark.skip(
                        reason="Opt in with scripts/run_verification.py --integration"
                    )
                )


@pytest.fixture
def controlled_clock():
    return ControlledClock()


@pytest.fixture
def hostile_principals():
    """Synthetic cross-store principals for future authorization matrix tests."""
    return {
        "buyer": "buyer-a",
        "other_buyer": "buyer-b",
        "merchant": "merchant-a",
        "other_merchant": "merchant-b",
        "store": "store-a",
        "other_store": "store-b",
    }


@pytest.fixture(autouse=True)
def block_live_provider_calls(monkeypatch):
    import requests
    import aiosmtplib
    import httpx

    calls = []

    def forbidden_http(*args, **kwargs):
        calls.append("http")
        raise AssertionError("Live provider HTTP is forbidden in verification")

    async def forbidden_email(*args, **kwargs):
        calls.append("email")
        raise AssertionError("Live email is forbidden in verification")

    monkeypatch.setattr(requests.sessions.Session, "request", forbidden_http)
    monkeypatch.setattr(aiosmtplib, "send", forbidden_email)
    # MockTransport/ASGITransport still work; actual provider sockets do not.
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden_email)
    yield
    assert not calls, "Unexpected provider call attempted; mock the adapter explicitly"
