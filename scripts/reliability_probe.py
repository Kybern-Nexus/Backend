"""Bounded synthetic load and owned TCP fault injection; never target production."""

import argparse
import asyncio
import json
import math
import os
import sys
import tempfile
import time
from collections import Counter
from contextlib import AsyncExitStack, suppress
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment, test_search_url

BASE = "http://127.0.0.1:8011"


def percentile(values, fraction):
    if not 0 < fraction <= 1:
        raise ValueError("Percentile must be in (0, 1]")
    return (
        sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)]
        if values
        else None
    )


class FaultProxy:
    """Closes only connections passing through this task's private loopback listener."""

    def __init__(self, target):
        self.target = target
        self.online = True
        self.writers = set()

    async def start(self):
        self.server = await asyncio.start_server(self.accept, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def accept(self, reader, writer):
        if not self.online:
            writer.close()
            return
        upstream = None
        tasks = []
        try:
            other, upstream = await asyncio.open_connection("127.0.0.1", self.target)
            self.writers.update([writer, upstream])

            async def copy(source, destination):
                while data := await source.read(65536):
                    destination.write(data)
                    await destination.drain()

            tasks = [
                asyncio.create_task(copy(reader, upstream)),
                asyncio.create_task(copy(other, writer)),
            ]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except (OSError, ConnectionError):
            pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for item in [writer, upstream]:
                if item:
                    self.writers.discard(item)
                    item.close()
                    with suppress(OSError):
                        await item.wait_closed()

    def cut(self):
        self.online = False
        for writer in tuple(self.writers):
            writer.close()

    async def close(self):
        self.cut()
        self.server.close()
        await self.server.wait_closed()


async def fixture(mode, run, env):
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(ROOT / "scripts/browser_verification.py"),
        mode,
        run,
        cwd=ROOT,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await process.communicate()
    if process.returncode:
        raise RuntimeError(
            f"Synthetic fixture {mode} failed; credentials/output withheld"
        )
    return (
        json.loads(stdout.decode().strip().splitlines()[-1])
        if mode in {"seed", "web"}
        else None
    )


async def stage(client, routes, concurrency, count):
    semaphore = asyncio.Semaphore(concurrency)
    samples = {label: [] for label, _ in routes}
    codes = {label: Counter() for label, _ in routes}

    async def request(index):
        label, path = routes[index % len(routes)]
        async with semaphore:
            started = time.perf_counter()
            try:
                response = await client.get(path)
                code = str(response.status_code)
            except httpx.HTTPError:
                code = "transport_error"
            samples[label].append((time.perf_counter() - started) * 1000)
            codes[label][code] += 1

    started = time.perf_counter()
    timed_out = False
    try:
        await asyncio.wait_for(asyncio.gather(*(request(i) for i in range(count))), 60)
    except TimeoutError:
        timed_out = True
    elapsed = time.perf_counter() - started
    completed = sum(sum(value.values()) for value in codes.values())
    return {
        "concurrency": concurrency,
        "requests": count,
        "elapsed_seconds": round(elapsed, 3),
        "requests_per_second": round(completed / elapsed, 2),
        "completed": completed,
        "timed_out": timed_out,
        "routes": {
            name: {
                "count": len(values),
                "status": dict(codes[name]),
                "p50_ms": round(percentile(values, 0.5), 2),
                "p95_ms": round(percentile(values, 0.95), 2),
                "p99_ms": round(percentile(values, 0.99), 2),
                "max_ms": round(max(values), 2),
            }
            for name, values in samples.items()
            if values
        },
    }


async def sustained_stage(client, routes, seconds, rate, concurrency):
    """Fixed arrivals with bounded in-flight work; never hide missed arrivals."""
    samples = {label: [] for label, _ in routes}
    codes = {label: Counter() for label, _ in routes}
    active = set()
    skipped = Counter()
    lag = []
    count = int(seconds * rate)
    started = time.perf_counter()
    launched = 0

    async def request(index):
        label, path = routes[index % len(routes)]
        before = time.perf_counter()
        try:
            code = str((await client.get(path)).status_code)
        except httpx.HTTPError:
            code = "transport_error"
        samples[label].append((time.perf_counter() - before) * 1000)
        codes[label][code] += 1

    try:
        for index in range(count):
            target = started + index / rate
            await asyncio.sleep(max(0, target - time.perf_counter()))
            delay = time.perf_counter() - target
            lag.append(delay * 1000)
            for task in tuple(active):
                if task.done():
                    task.result()
                    active.remove(task)
            if delay >= 1 / rate:
                skipped["generator_late"] += 1
            elif len(active) >= concurrency:
                skipped["in_flight_limit"] += 1
            else:
                active.add(asyncio.create_task(request(index)))
                launched += 1
        # Preserve the requested offering window even when the final request is fast.
        await asyncio.sleep(max(0, started + seconds - time.perf_counter()))
        await asyncio.wait_for(asyncio.gather(*active), 10)
    finally:
        for task in active:
            if not task.done():
                task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
    elapsed = time.perf_counter() - started
    completed = sum(sum(value.values()) for value in codes.values())
    return {
        "mode": "fixed_arrival_rate",
        "duration_seconds": seconds,
        "offered_rate_per_second": rate,
        "in_flight_limit": concurrency,
        "offered": count,
        "launched": launched,
        "completed": completed,
        "skipped": dict(skipped),
        "elapsed_seconds_including_drain": round(elapsed, 3),
        "completed_per_second_including_drain": round(completed / elapsed, 2),
        "generator_lag_p95_ms": round(percentile(lag, 0.95), 2),
        "routes": {
            name: {
                "count": len(values),
                "status": dict(codes[name]),
                "p50_ms": round(percentile(values, 0.5), 2),
                "p95_ms": round(percentile(values, 0.95), 2),
                "p99_ms": round(percentile(values, 0.99), 2),
                "max_ms": round(max(values), 2),
            }
            for name, values in samples.items()
            if values
        },
        "passed": completed == count
        and not skipped
        and all(set(value) == {"200"} for value in codes.values()),
    }


async def main(args):
    if (
        not 20 <= args.requests <= 1000
        or not args.concurrency
        or len(args.concurrency) > 6
        or any(not 1 <= n <= 32 for n in args.concurrency)
    ):
        raise ValueError("Use 20..1000 requests and concurrency 1..32")
    seconds = getattr(args, "sustain_seconds", 0)
    rate = getattr(args, "arrival_rate", 5)
    sustain_concurrency = getattr(args, "sustain_concurrency", 8)
    if (
        not 0 <= seconds <= 300
        or not 1 <= rate <= 20
        or not 1 <= sustain_concurrency <= 32
        or seconds * rate > 3000
    ):
        raise ValueError(
            "Use sustain duration 0..300s, rate 1..20/s, concurrency 1..32, at most 3000 arrivals"
        )
    cart_rounds = getattr(args, "cart_rounds", 0)
    if not 0 <= cart_rounds <= 100:
        raise ValueError("Use cart rounds 0..100")
    cart_search_fault = getattr(args, "cart_search_fault", False)
    if cart_search_fault and cart_rounds < 4:
        raise ValueError("Active cart search fault requires cart rounds >=4")
    cart_db_fault = getattr(args, "cart_db_fault", False)
    if cart_db_fault and cart_rounds < 4:
        raise ValueError("Database write fault requires cart rounds >=4")
    response_loss = getattr(args, "cart_response_loss", False)
    if response_loss and cart_rounds < 4:
        raise ValueError("Response-loss fault requires cart rounds >=4")
    cart_pause = getattr(args, "cart_pause_seconds", 0.1)
    if not 0.1 <= cart_pause <= 3:
        raise ValueError("Use cart pause 0.1..3 seconds")
    source = dict(os.environ)
    isolated = isolated_environment(source)
    search = urlsplit(test_search_url(source))
    redis = urlsplit(isolated["REDIS_URL"])
    # Refuse an existing API: never kill/reuse somebody else's application.
    try:
        _, writer = await asyncio.open_connection("127.0.0.1", 8011)
    except OSError:
        pass
    else:
        writer.close()
        raise RuntimeError(
            "Port 8011 is occupied; stop only your own verification server first"
        )
    proxies = []
    server = None
    seeded = False
    run = str(uuid4())
    report = {
        "schema_version": 1,
        "scope": "Synthetic local engineering baseline; not a production SLO/capacity certification",
        "api_processes": 1,
        "run_id": run,
        "stages": [],
        "drills": [],
    }
    report["generator"] = "closed-loop HTTP client, generator/proxies/API co-located"
    report["host_visible_cpu_count"] = os.cpu_count()
    for label, path in [
        ("cpu_max", "/sys/fs/cgroup/cpu.max"),
        ("memory_max", "/sys/fs/cgroup/memory.max"),
    ]:
        try:
            report[label] = Path(path).read_text().strip()
        except OSError:
            report[label] = None
    env = dict(
        source,
        DEBUG="false",
        IO_TIMEOUT_SECONDS="1",
        IO_CONNECT_TIMEOUT_SECONDS="1",
        DB_CONNECT_TIMEOUT="2",
        MARTSPLAZA_BROWSER_SEARCH_RUN=run,
    )
    try:
        for port in [int(isolated["DB_PORT"]), redis.port or 6379, search.port or 9200]:
            if not 1 <= port <= 65535:
                raise ValueError("Invalid loopback dependency port")
            proxies.append(await FaultProxy(port).start())
        db_proxy, redis_proxy, search_proxy = proxies
        redis_authority = (
            redis.netloc.rsplit("@", 1)[0] + "@" if "@" in redis.netloc else ""
        )
        env.update(
            TEST_DB_PORT=str(db_proxy.port),
            TEST_REDIS_URL=redis._replace(
                netloc=redis_authority + f"127.0.0.1:{redis_proxy.port}"
            ).geturl(),
            TEST_SEARCH_URL=f"http://127.0.0.1:{search_proxy.port}",
        )
        accounts = await fixture("seed", run, env)
        seeded = True
        store = await fixture("web", run, env)
        await fixture("project", run, env)
        with tempfile.TemporaryFile() as log:
            server = await asyncio.create_subprocess_exec(
                sys.executable,
                str(ROOT / "scripts/browser_verification.py"),
                "serve",
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=log,
            )
            async with httpx.AsyncClient(
                base_url=BASE,
                timeout=5,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=32),
            ) as client:
                for _ in range(60):
                    try:
                        if (await client.get("/openapi.json")).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    if server.returncode is not None:
                        raise RuntimeError(
                            "Owned verification API failed to start; private log withheld"
                        )
                    await asyncio.sleep(0.25)
                else:
                    raise RuntimeError("Owned verification API startup timed out")

                async def login():
                    token = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
                    return await client.post(
                        "/api/v1/auth/login",
                        headers={
                            "Origin": "http://127.0.0.1:3011",
                            "X-CSRF-Token": token,
                        },
                        json={
                            "email": accounts["buyer"]["email"],
                            "password": "SyntheticBrowserPassword!123",
                        },
                    )

                assert (await login()).status_code == 200
                routes = [
                    ("catalog", "/api/v1/catalog/products"),
                    ("store", "/api/v1/store/public/" + store["store_id"]),
                    (
                        "search",
                        "/api/v1/discovery/products?store_id="
                        + store["store_id"]
                        + "&q=cotton",
                    ),
                    ("cart", "/api/v1/commerce/cart"),
                ]
                for _, path in routes:
                    result = await client.get(path)
                    assert result.status_code == 200
                # Confirm search actually returned fixture products, rather than timing an empty fallback.
                search_result = (await client.get(routes[2][1])).json()
                assert (
                    search_result["items"]
                    and search_result["consistency"] == "eventual"
                )
                for concurrency in args.concurrency:
                    report["stages"].append(
                        await stage(client, routes, concurrency, args.requests)
                    )
                if seconds:
                    report["sustained"] = await sustained_stage(
                        client, routes, seconds, rate, sustain_concurrency
                    )
                if cart_rounds:
                    from scripts.reliability_mixed import (
                        ActiveSearchFault,
                        mixed_cart_stage,
                    )

                    product = (
                        await client.get(
                            routes[0][1] + "?store_id=" + store["store_id"]
                        )
                    ).json()["items"][0]
                    variant = product["variants"][0]
                    selection = {
                        "product_id": product["id"],
                        "variant_id": variant["id"],
                        "unit_id": variant["units"][0]["id"],
                    }
                    async with AsyncExitStack() as stack:
                        cohort, tokens = [], []
                        for name in ["buyer", "returning", "navigation", "discovery"]:
                            if name == "buyer":
                                actor = client
                            else:
                                actor = await stack.enter_async_context(
                                    httpx.AsyncClient(base_url=BASE, timeout=5)
                                )
                                token = (await actor.get("/api/v1/auth/csrf")).json()[
                                    "csrf_token"
                                ]
                                signed = await actor.post(
                                    "/api/v1/auth/login",
                                    headers={
                                        "Origin": "http://127.0.0.1:3011",
                                        "X-CSRF-Token": token,
                                    },
                                    json={
                                        "email": accounts[name]["email"],
                                        "password": "SyntheticBrowserPassword!123",
                                    },
                                )
                                assert signed.status_code == 200
                            identity = (await actor.get("/api/v1/auth/session")).json()
                            assert identity["user_data"]["id"] == accounts[name]["id"]
                            tokens.append(
                                (await actor.get("/api/v1/auth/csrf")).json()[
                                    "csrf_token"
                                ]
                            )
                            cohort.append(actor)
                        operation = mixed_cart_stage(
                            cohort,
                            tokens,
                            selection,
                            [path for _, path in routes[:3]],
                            cart_rounds,
                            fault=ActiveSearchFault(search_proxy, client, routes[2][1])
                            if cart_search_fault
                            else None,
                            pause=cart_pause,
                        )
                        from scripts.reliability_resources import monitored

                        report["mixed_resources"] = []
                        report["mixed_cart"] = await monitored(
                            server.pid, proxies, operation, report["mixed_resources"]
                        )
                if cart_db_fault:
                    from scripts.reliability_database import (
                        LocalCartLock,
                        database_write_fault,
                    )

                    report["database_write_fault"] = {"passed": False}
                    lock = LocalCartLock(
                        isolated, accounts["buyer"]["id"], accounts["buyer"]["email"]
                    )
                    await database_write_fault(
                        client,
                        tokens[0],
                        selection,
                        lock,
                        db_proxy,
                        report["database_write_fault"],
                    )
                if response_loss:
                    from scripts.reliability_database import committed_response_loss

                    report["committed_response_loss"] = {"passed": False}
                    await committed_response_loss(
                        client, tokens[0], selection, report["committed_response_loss"]
                    )
                for name, proxy, operation in [
                    (
                        "postgres",
                        db_proxy,
                        lambda: client.get("/api/v1/catalog/products"),
                    ),
                    ("redis", redis_proxy, login),
                    ("elasticsearch", search_proxy, lambda: client.get(routes[2][1])),
                ]:
                    proxy.cut()
                    await asyncio.sleep(0.1)
                    before = time.perf_counter()
                    try:
                        failed = await operation()
                        status = failed.status_code
                    except httpx.HTTPError:
                        status = "transport_error"
                    finally:
                        proxy.online = True
                    attempts = []
                    for _ in range(10):
                        try:
                            result = await operation()
                            attempts.append(result.status_code)
                            if result.status_code == 200:
                                break
                        except httpx.HTTPError:
                            attempts.append("transport_error")
                        await asyncio.sleep(0.2)
                    report["drills"].append(
                        {
                            "dependency": name,
                            "outage_status": status,
                            "recovery_attempts": attempts,
                            "elapsed_seconds": round(time.perf_counter() - before, 3),
                            "same_api_process": server.returncode is None,
                        }
                    )
                    report["drills"][-1]["passed"] = (
                        status == 503 and attempts[-1] == 200
                    )
                    assert report["drills"][-1]["passed"]
                try:
                    status_lines = (
                        Path(f"/proc/{server.pid}/status").read_text().splitlines()
                    )
                    report["api_memory"] = {
                        line.split(":", 1)[0]: line.split(":", 1)[1].strip()
                        for line in status_lines
                        if line.startswith(("VmHWM:", "VmRSS:", "Threads:"))
                    }
                except OSError:
                    report["api_memory"] = None
                report["success"] = all(
                    not entry["timed_out"] and entry["completed"] == entry["requests"]
                    for entry in report["stages"]
                ) and all(
                    set(route["status"]) == {"200"}
                    for entry in report["stages"]
                    for route in entry["routes"].values()
                )
                if seconds:
                    report["success"] = (
                        report["success"] and report["sustained"]["passed"]
                    )
                if cart_rounds:
                    report["success"] = (
                        report["success"] and report["mixed_cart"]["passed"]
                    )
    except Exception as error:
        report["success"] = False
        report["failure_type"] = type(error).__name__
        raise
    finally:
        for proxy in proxies:
            proxy.online = True
        if server and server.returncode is None:
            server.terminate()
            try:
                await asyncio.wait_for(server.wait(), 10)
            except TimeoutError:
                server.kill()
                await server.wait()
        try:
            if seeded:
                await fixture("cleanup", run, env)
            report["cleanup_complete"] = True
        finally:
            for proxy in proxies:
                await proxy.close()
            report.setdefault("success", False)
            args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "success": report["success"],
                "stages": len(report["stages"]),
                "drills": len(report["drills"]),
            }
        )
    )
    if not report["success"]:
        raise SystemExit(
            "Baseline recorded failed or missed requests; inspect aggregate evidence"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 4, 8, 16])
    parser.add_argument("--sustain-seconds", type=int, default=0)
    parser.add_argument("--arrival-rate", type=int, default=5)
    parser.add_argument("--sustain-concurrency", type=int, default=8)
    parser.add_argument("--cart-pause-seconds", type=float, default=0.1)
    parser.add_argument("--cart-response-loss", action="store_true")
    parser.add_argument("--cart-db-fault", action="store_true")
    parser.add_argument("--cart-search-fault", action="store_true")
    parser.add_argument("--cart-rounds", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(main(parser.parse_args()))
