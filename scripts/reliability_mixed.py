"""Small owned-session read/write cohort; no payments or external effects."""

import asyncio
import time
from collections import Counter

import httpx


async def mixed_cart_stage(clients, tokens, selection, public_routes, rounds):
    if not 1 <= rounds <= 100 or len(clients) != 4 or len(tokens) != 4:
        raise ValueError("Use four isolated clients and 1..100 cart rounds")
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
                public = await request(
                    client,
                    "public_read",
                    "GET",
                    public_routes[turn % len(public_routes)],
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
                await asyncio.sleep(0.1)
            return {"cohort": index, "passed": True}
        except (AssertionError, KeyError, ValueError, httpx.HTTPError) as error:
            # Never include a response, session cookie or customer identifier.
            return {
                "cohort": index,
                "passed": False,
                "failure_type": type(error).__name__,
            }

    outcomes = await asyncio.gather(
        *(buyer(i, client, tokens[i]) for i, client in enumerate(clients))
    )
    # Read all carts again after every writer has finished: cross-account leaks
    # can otherwise hide behind immediately reading one's own last write.
    for index, client in enumerate(clients):
        try:
            final = await request(client, "cart_read", "GET", "/api/v1/commerce/cart")
            assert final.status_code == 200
            verify(final.json(), index * 2 + 1 + (rounds - 1) % 2, rounds)
        except (AssertionError, KeyError, ValueError, httpx.HTTPError) as error:
            outcomes[index] = {
                "cohort": index,
                "passed": False,
                "failure_type": type(error).__name__,
            }
    from scripts.reliability_probe import percentile

    return {
        "mode": "four_buyer_paced_closed_loop",
        "buyers": 4,
        "rounds_per_buyer": rounds,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "outcomes": outcomes,
        "passed": all(outcome["passed"] for outcome in outcomes),
        "requests": {
            label: {
                "status": dict(values),
                "completed": sum(values.values()),
                "p95_ms": round(percentile(elapsed[label], 0.95), 2),
            }
            for label, values in codes.items()
        },
    }
