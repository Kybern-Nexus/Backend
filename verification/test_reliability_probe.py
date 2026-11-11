"""Probe safety, reported quantiles and actual owned-connection fault semantics."""

import asyncio
from types import SimpleNamespace

import pytest

from api.v1.database import registry  # noqa: F401 - register integration metadata
from scripts.reliability_probe import FaultProxy, main, percentile


def test_nearest_rank_quantiles_include_slow_tail_and_empty_data_is_unknown():
    assert percentile([40, 10, 30, 20], 0.5) == 20
    assert percentile([40, 10, 30, 20], 0.95) == 40
    assert percentile([40, 10, 30, 20], 0.99) == 40
    assert percentile([], 0.95) is None
    for fraction in [0, -1, 1.01]:
        with pytest.raises(ValueError):
            percentile([1], fraction)


@pytest.mark.parametrize(
    "requests,concurrency",
    [(0, [1]), (1001, [1]), (20, []), (20, [0]), (20, [33]), (20, [1] * 7)],
)
def test_invalid_load_cannot_start_network_activity(
    monkeypatch, tmp_path, requests, concurrency
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Network must not start for an invalid workload")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    output = tmp_path / "report.json"
    with pytest.raises(ValueError):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=requests, concurrency=concurrency, output=output
                )
            )
        )
    assert not output.exists()


def test_production_dependency_host_is_refused_before_any_connection(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("TEST_DB_HOST", "production.example")

    async def forbidden(*args, **kwargs):
        raise AssertionError("Network must not start for a non-local dependency")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(RuntimeError, match="loopback"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20, concurrency=[1], output=tmp_path / "report.json"
                )
            )
        )


@pytest.mark.integration
def test_fault_proxy_drops_its_existing_connections_and_recovers():
    async def exercise():
        async def echo(reader, writer):
            try:
                while data := await reader.read(100):
                    writer.write(data)
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        upstream = await asyncio.start_server(echo, "127.0.0.1", 0)
        proxy = await FaultProxy(upstream.sockets[0].getsockname()[1]).start()
        clients = []
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            clients.append(writer)
            writer.write(b"synthetic")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(9), 1) == b"synthetic"
            proxy.cut()
            assert await asyncio.wait_for(reader.read(1), 1) == b""
            refused, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            clients.append(writer)
            assert await asyncio.wait_for(refused.read(1), 1) == b""
            proxy.online = True
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
            clients.append(writer)
            writer.write(b"recovered")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(9), 1) == b"recovered"
        finally:
            for writer in clients:
                writer.close()
                await writer.wait_closed()
            await proxy.close()
            upstream.close()
            await upstream.wait_closed()

    asyncio.run(exercise())


def test_slow_session_authentication_does_not_block_event_loop(monkeypatch):
    import threading

    from starlette.requests import Request

    from api.infrastructure.identity import http

    entered = threading.Event()
    release = threading.Event()
    user = object()

    def slow_authentication(*args):
        entered.set()
        assert release.wait(2), "Event loop could not release blocked authentication"
        return user, object()

    monkeypatch.setattr(http.sessions, "authenticate", slow_authentication)

    async def check():
        request = Request({"type": "http", "method": "GET", "headers": []})
        pending = asyncio.create_task(http.current_user(request, object()))
        try:
            for _ in range(100):
                if entered.is_set():
                    break
                await asyncio.sleep(0.005)
            assert entered.is_set()
            assert not pending.done()
            release.set()
            assert await asyncio.wait_for(pending, 1) is user
            assert request.state.user is user
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)

    asyncio.run(check())
