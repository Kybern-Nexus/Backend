"""Real isolated pool exhaustion, overflow release and stale-socket recovery."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError

from api.infrastructure.settings import Settings
from api.v1.database import registry  # noqa: F401 - register integration cleanup models
from api.v1.database.db import create_database_engine, engine
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def bounded():
    assert engine.url.database == "backend_verify"
    assert engine.url.host in {"localhost", "127.0.0.1", "::1"}
    configured = settings.model_copy(
        update={
            "DB_POOL_SIZE": 1,
            "DB_POOL_MAX_OVERFLOW": 1,
            "DB_POOL_TIMEOUT_SECONDS": 0.2,
            "DB_POOL_RECYCLE_SECONDS": 60,
        }
    )
    owned = create_database_engine(configured)
    try:
        yield owned
    finally:
        owned.dispose()


def test_exhaustion_is_bounded_and_releases_overflow(bounded):
    def checkout():
        started = time.monotonic()
        with pytest.raises(TimeoutError), bounded.connect():
            pytest.fail("Exhausted pool opened a third connection")
        return time.monotonic() - started

    with bounded.connect() as first, bounded.connect() as second:
        assert first.scalar(text("select 1")) == 1
        assert second.scalar(text("select 1")) == 1
        assert bounded.pool.checkedout() == 2
        with ThreadPoolExecutor(max_workers=1) as executor:
            waited = executor.submit(checkout).result(timeout=5)
        assert 0.18 <= waited < 3
        assert bounded.pool.checkedout() == 2
    assert bounded.pool.checkedout() == 0
    assert bounded.pool.checkedin() == 1
    assert bounded.pool.overflow() == 0
    with bounded.connect() as recovered:
        assert recovered.scalar(text("select 1")) == 1
    assert bounded.pool.checkedout() == 0


def test_pre_ping_replaces_owned_stale_connection(bounded):
    with bounded.connect() as owned:
        original = owned.scalar(text("select pg_backend_pid()"))
    # Kill only the test-created idle connection, never a service container or
    # an arbitrary session. The isolated engine is separate from this pool.
    with engine.connect() as control:
        assert control.scalar(
            text("select pg_terminate_backend(:pid)"), {"pid": original}
        )
    with bounded.connect() as recovered:
        assert recovered.scalar(text("select pg_backend_pid()")) != original
        assert recovered.scalar(text("select 1")) == 1
    assert bounded.pool.checkedout() == 0


def test_query_error_does_not_leak_checked_out_connection(bounded):
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError), bounded.connect() as owned:
        owned.execute(text("select 1 / 0"))
    assert bounded.pool.checkedout() == 0
    with bounded.connect() as recovered:
        assert recovered.scalar(text("select 1")) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"DB_POOL_SIZE": 0},
        {"DB_POOL_SIZE": 101},
        {"DB_POOL_MAX_OVERFLOW": -1},
        {"DB_POOL_MAX_OVERFLOW": 101},
        {"DB_POOL_TIMEOUT_SECONDS": 0},
        {"DB_POOL_TIMEOUT_SECONDS": 61},
        {"DB_POOL_RECYCLE_SECONDS": 0},
        {"DB_POOL_RECYCLE_SECONDS": 86401},
    ],
)
def test_invalid_pool_limits_fail_before_network(overrides):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **(settings.model_dump() | overrides))
    assert {item["loc"][0] for item in error.value.errors()} == set(overrides)
