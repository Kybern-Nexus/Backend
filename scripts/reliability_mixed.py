"""Small owned-session read/write cohort; no payments or external effects."""

import asyncio
import time
from collections import Counter

import httpx


async def mixed_cart_stage(
    clients, tokens, selection, public_routes, rounds, fault=None, pause=0.1
):
    if not 1 <= rounds <= 100 or len(clients) != 4 or len(tokens) != 4:
        raise ValueError("Use four isolated clients and 1..100 cart rounds")
    if not 0.1 <= pause <= 3:
        raise ValueError("Use a cart pause of 0.1..3 seconds")
    if fault and rounds < 4:
        raise ValueError("Active search fault requires at least four rounds")
    boundary = asyncio.Barrier(4)
    committed = asyncio.Barrier(4)
    ready, restored = asyncio.Event(), asyncio.Event()
    codes = {}
    elapsed = {}
    outcomes = []
    started = time.perf_counter()

    async def request(client, label, method, path, **kwargs):
        before = time.perf_counter()
        try:
            response = await client.request(method, path, **kwargs)
        except httpx.HTTPError:
            codes.setdefault(label, Counter())["transport_error"] += 1
            elapsed.setdefault(label, []).append((time.perf_counter() - before) * 1000)
            raise
        codes.setdefault(label, Counter())[str(response.status_code)] += 1
        elapsed.setdefault(label, []).append((time.perf_counter() - before) * 1000)
        return response

    def verify(cart, quantity, revision):
        assert cart["revision"] == revision, "Unexpected cart revision"
        items = [item for store in cart["stores"] for item in store["items"]]
        assert len(items) == 1, "Unexpected cart selection count"
        assert all(items[0][key] == value for key, value in selection.items()), (
            "Unexpected cart selection"
        )
        assert items[0]["quantity"] == str(quantity), (
            "Cart quantity crossed cohort boundaries"
        )

    async def buyer(index, client, token):
        try:
            for turn in range(rounds):
                fault_round = fault is not None and turn == rounds // 2
                if fault_round:
                    leader = await asyncio.wait_for(boundary.wait(), 10)
                    if leader == 0:
                        await fault.begin()
                        ready.set()
                    await asyncio.wait_for(ready.wait(), 10)
                public = await request(
                    client,
                    "public_read",
                    "GET",
                    public_routes[0]
                    if fault_round
                    else public_routes[turn % len(public_routes)],
                )
                assert public.status_code == 200
                before = await request(
                    client, "cart_read", "GET", "/api/v1/commerce/cart"
                )
                assert before.status_code == 200
                assert before.json()["revision"] == turn
                quantity = index * 2 + 1 + turn % 2
                body = dict(selection, expected_revision=turn, quantity=str(quantity))
                result = await request(
                    client,
                    "cart_write",
                    "PUT",
                    "/api/v1/commerce/cart/items",
                    headers={"X-CSRF-Token": token, "Origin": "http://127.0.0.1:3011"},
                    json=body,
                )
                assert result.status_code == 200
                verify(result.json(), quantity, turn + 1)
                if turn == 0:
                    replay = await request(
                        client,
                        "idempotent_write",
                        "PUT",
                        "/api/v1/commerce/cart/items",
                        headers={
                            "X-CSRF-Token": token,
                            "Origin": "http://127.0.0.1:3011",
                        },
                        json=body,
                    )
                    assert replay.status_code == 200
                    verify(replay.json(), quantity, turn + 1)
                    stale = await request(
                        client,
                        "stale_write",
                        "PUT",
                        "/api/v1/commerce/cart/items",
                        headers={
                            "X-CSRF-Token": token,
                            "Origin": "http://127.0.0.1:3011",
                        },
                        json=dict(body, quantity=str(quantity + 1)),
                    )
                    assert stale.status_code == 409
                after = await request(
                    client, "cart_read", "GET", "/api/v1/commerce/cart"
                )
                assert after.status_code == 200
                verify(after.json(), quantity, turn + 1)
                if fault_round:
                    fault.committed(index)
                    leader = await asyncio.wait_for(committed.wait(), 10)
                    if leader == 0:
                        await fault.end()
                        restored.set()
                    await asyncio.wait_for(restored.wait(), 10)
                await asyncio.sleep(pause)
            return {"cohort": index, "passed": True}
        except (
            AssertionError,
            KeyError,
            ValueError,
            TimeoutError,
            httpx.HTTPError,
        ) as error:
            # Never include a response, session cookie or customer identifier.
            return {
                "cohort": index,
                "passed": False,
                "failure_type": type(error).__name__,
            }

    try:
        outcomes = await asyncio.gather(
            *(buyer(i, client, tokens[i]) for i, client in enumerate(clients))
        )
    finally:
        if fault:
            fault.restore()
    # Read all carts again after every writer has finished: cross-account leaks
    # can otherwise hide behind immediately reading one's own last write.
    for index, client in enumerate(clients):
        try:
            final = await request(client, "cart_read", "GET", "/api/v1/commerce/cart")
            assert final.status_code == 200
            verify(final.json(), index * 2 + 1 + (rounds - 1) % 2, rounds)
        except (
            AssertionError,
            KeyError,
            ValueError,
            TimeoutError,
            httpx.HTTPError,
        ) as error:
            outcomes[index] = {
                "cohort": index,
                "passed": False,
                "failure_type": type(error).__name__,
            }
    from scripts.reliability_probe import percentile

    return {
        "active_fault": fault.report if fault else None,
        "mode": "four_buyer_paced_closed_loop",
        "buyers": 4,
        "rounds_per_buyer": rounds,
        "pause_seconds": pause,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "outcomes": outcomes,
        "passed": all(outcome["passed"] for outcome in outcomes)
        and (fault is None or fault.report["passed"]),
        "requests": {
            label: {
                "status": dict(values),
                "completed": sum(values.values()),
                "p95_ms": round(percentile(elapsed[label], 0.95), 2),
            }
            for label, values in codes.items()
        },
    }


class ActiveSearchFault:
    """Own-proxy search interruption spanning four verified cart commits."""

    def __init__(self, proxy, client, path):
        self.proxy, self.client, self.path = proxy, client, path
        self.writers = set()
        self.report = {"dependency": "elasticsearch", "passed": False}

    async def begin(self):
        self.proxy.cut()
        self.started = time.perf_counter()
        await asyncio.sleep(0.1)
        response = await self.client.get(self.path)
        self.report["outage_status"] = response.status_code
        assert response.status_code == 503

    def committed(self, index):
        assert not self.proxy.online
        self.writers.add(index)

    async def end(self):
        self.restore()
        attempts = []
        for _ in range(10):
            try:
                attempts.append((await self.client.get(self.path)).status_code)
            except httpx.HTTPError:
                attempts.append("transport_error")
            if attempts[-1] == 200:
                break
            await asyncio.sleep(0.2)
        self.report.update(
            recovery_attempts=attempts,
            verified_cart_writers_during_fault=len(self.writers),
            elapsed_seconds=round(time.perf_counter() - self.started, 3),
            passed=attempts[-1] == 200 and len(self.writers) == 4,
        )
        assert self.report["passed"]

    def restore(self):
        self.proxy.online = True
