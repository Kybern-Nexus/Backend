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
    monkeypatch.setattr(
        httpx.AsyncHTTPTransport, "handle_async_request", forbidden_email
    )
    yield
    assert not calls, "Unexpected provider call attempted; mock the adapter explicitly"


@pytest.fixture(autouse=True)
def clean_notification_activity_intents(request):
    """Dispatcher tests require isolation from other tests' new domain intents.

    Production intents are never touched: this runs only on the explicit isolated
    integration database and removes only activity records created by this test,
    after its domain fixtures have finished. Existing source records are retained.
    """
    if os.environ.get(
        "MARTSPLAZA_INTEGRATION_TESTS"
    ) != "1" or not request.node.get_closest_marker("integration"):
        yield
        return
    from sqlalchemy import select, delete
    from api.v1.database.db import SessionLocal
    from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline
    from api.modules.notifications.events import SOURCE_EVENTS
    from verification.notification_cleanup import cleanup_sources

    with SessionLocal() as db:
        assert db.bind.url.database == "backend_verify"
        old = set(
            db.scalars(
                select(OutboxEvent.id).where(OutboxEvent.event_type.in_(SOURCE_EVENTS))
            )
        )
        deadlines = set(
            db.scalars(
                select(PersistedDeadline.id).where(
                    PersistedDeadline.event_type.in_(SOURCE_EVENTS)
                )
            )
        )
    yield
    with SessionLocal.begin() as db:
        created = (
            set(
                db.scalars(
                    select(OutboxEvent.id).where(
                        OutboxEvent.event_type.in_(SOURCE_EVENTS)
                    )
                )
            )
            - old
        )
        cleanup_sources(db, list(created))
        new_deadlines = (
            set(
                db.scalars(
                    select(PersistedDeadline.id).where(
                        PersistedDeadline.event_type.in_(SOURCE_EVENTS)
                    )
                )
            )
            - deadlines
        )
        db.execute(
            delete(PersistedDeadline).where(PersistedDeadline.id.in_(new_deadlines))
        )


@pytest.fixture
def browser_redis_lifespan(monkeypatch):
    """Keep real browser throttling, with a client owned/closed by its ASGI loop."""
    from contextlib import asynccontextmanager
    from api.infrastructure.clients import create_redis_client
    from api.v1.app.cart.managers import cart_manager
    from api.v1.utils.config import settings

    @asynccontextmanager
    async def lifespan(app):
        client = create_redis_client(settings)
        monkeypatch.setattr(cart_manager, "response", client)
        try:
            yield
        finally:
            await client.aclose()

    return lifespan
