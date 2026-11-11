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


@pytest.mark.parametrize(
    "seconds,rate,concurrency",
    [
        (-1, 5, 8),
        (301, 5, 8),
        (60, 0, 8),
        (60, 21, 8),
        (60, 5, 0),
        (60, 5, 33),
        (300, 20, 8),
    ],
)
def test_invalid_sustained_load_is_refused_before_any_network(
    monkeypatch, tmp_path, seconds, rate, concurrency
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid sustained load must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="sustain"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    sustain_seconds=seconds,
                    arrival_rate=rate,
                    sustain_concurrency=concurrency,
                )
            )
        )


def test_sustained_load_exposes_backpressure_without_unbounded_inflight_work():
    import httpx

    from scripts.reliability_probe import sustained_stage

    current = peak = 0

    async def delayed(request):
        nonlocal current, peak
        current += 1
        peak = max(peak, current)
        try:
            await asyncio.sleep(0.03)
            return httpx.Response(200)
        finally:
            current -= 1

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(delayed), base_url="http://synthetic.test"
        ) as client:
            result = await sustained_stage(client, [("slow", "/")], 0.1, 200, 1)
        assert peak == 1 and current == 0
        assert result["offered"] == 20
        assert result["offered"] == result["completed"] + sum(
            result["skipped"].values()
        )
        assert result["launched"] == result["completed"]
        assert result["skipped"]["in_flight_limit"] > 0
        assert not result["passed"]

    asyncio.run(check())


def test_sustained_load_records_non200_and_transport_failures_without_hiding_them():
    import httpx

    from scripts.reliability_probe import sustained_stage

    async def failing(request):
        if request.url.path == "/timeout":
            raise httpx.ReadTimeout("Synthetic timeout", request=request)
        return httpx.Response(503)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(failing), base_url="http://synthetic.test"
        ) as client:
            result = await sustained_stage(
                client, [("unavailable", "/503"), ("timeout", "/timeout")], 0.2, 10, 2
            )
        assert result["completed"] == result["offered"] == 2
        assert not result["skipped"]
        assert result["routes"]["unavailable"]["status"] == {"503": 1}
        assert result["routes"]["timeout"]["status"] == {"transport_error": 1}
        assert not result["passed"]

    asyncio.run(check())


@pytest.mark.parametrize("rounds", [-1, 101])
def test_mixed_cart_round_limit_is_checked_before_network(
    monkeypatch, tmp_path, rounds
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid cart workload must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="cart rounds"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    cart_rounds=rounds,
                )
            )
        )


@pytest.mark.parametrize("rounds", [0, 1, 3])
def test_active_fault_needs_enough_cart_rounds_before_network(
    monkeypatch, tmp_path, rounds
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid fault window must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="requires"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    cart_rounds=rounds,
                    cart_search_fault=True,
                )
            )
        )


@pytest.mark.parametrize("rounds", [0, 1, 3])
def test_database_fault_needs_cart_workload_before_network(
    monkeypatch, tmp_path, rounds
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid database fault must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="requires"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    cart_rounds=rounds,
                    cart_db_fault=True,
                )
            )
        )


@pytest.mark.parametrize("rounds", [0, 1, 3])
def test_response_loss_requires_cart_workload_before_network(
    monkeypatch, tmp_path, rounds
):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid response loss must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="requires"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    cart_rounds=rounds,
                    cart_response_loss=True,
                )
            )
        )


@pytest.mark.parametrize("pause", [0, 3.1, float("nan")])
def test_invalid_cart_pause_cannot_open_network(monkeypatch, tmp_path, pause):
    async def forbidden(*args, **kwargs):
        raise AssertionError("Invalid pacing must not open a socket")

    monkeypatch.setattr(asyncio, "open_connection", forbidden)
    with pytest.raises(ValueError, match="pause"):
        asyncio.run(
            main(
                SimpleNamespace(
                    requests=20,
                    concurrency=[1],
                    output=tmp_path / "report.json",
                    cart_pause_seconds=pause,
                )
            )
        )


def test_resource_sampler_stops_when_the_workload_fails():
    import os

    from scripts.reliability_resources import monitored

    async def check():
        async def fail():
            await asyncio.sleep(0.03)
            raise RuntimeError("Synthetic workload failure")

        samples = []
        with pytest.raises(RuntimeError, match="Synthetic"):
            await monitored(os.getpid(), [], fail(), samples, interval=0.005)
        assert len(samples) >= 2
        assert samples[-1]["rss_kib"] > 0
        assert not any(
            task.get_name() == "reliability-resource-sampler"
            for task in asyncio.all_tasks()
        )

    asyncio.run(check())
