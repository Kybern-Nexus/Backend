"""The mixed workload must detect private-cart leaks and rejected writes."""

import asyncio
from contextlib import AsyncExitStack

import httpx
import pytest

from scripts.reliability_mixed import ActiveSearchFault, mixed_cart_stage


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "shared_cart",
        "write_failure",
        "replay_mutation",
        "stale_accept",
        "search_affects_write",
    ],
)
@pytest.mark.parametrize("active", [False, True])
def test_mixed_workload_requires_private_durable_carts_and_successful_writes(
    fault, active
):
    selection = {"product_id": "product", "variant_id": "variant", "unit_id": "unit"}
    states = {}
    rounds = 4 if active else 2

    class Proxy:
        online = True

        def cut(self):
            self.online = False

    proxy = Proxy()

    async def route(request):
        import json

        if request.url.path == "/search":
            return httpx.Response(200 if proxy.online else 503, json={})
        if request.url.path == "/public":
            return httpx.Response(200, json={})
        actor = "shared" if fault == "shared_cart" else request.headers["X-Actor"]
        current = states.setdefault(actor, {"revision": 0, "stores": []})
        if request.method == "PUT":
            if fault == "write_failure" or (
                fault == "search_affects_write" and not proxy.online
            ):
                return httpx.Response(503)
            body = json.loads(request.content)
            same = (
                bool(current["stores"])
                and current["stores"][0]["items"][0]["quantity"] == body["quantity"]
            )
            if same and fault != "replay_mutation":
                return httpx.Response(200, json=current)
            if (
                body["expected_revision"] != current["revision"]
                and fault != "stale_accept"
                and not (same and fault == "replay_mutation")
            ):
                return httpx.Response(409)
            current = {
                "revision": current["revision"] + 1,
                "stores": [{"items": [dict(selection, quantity=body["quantity"])]}],
            }
            states[actor] = current
        return httpx.Response(200, json=current)

    async def check():
        async with AsyncExitStack() as stack:
            clients = [
                await stack.enter_async_context(
                    httpx.AsyncClient(
                        base_url="http://synthetic.test",
                        transport=httpx.MockTransport(route),
                        headers={"X-Actor": str(i)},
                    )
                )
                for i in range(4)
            ]
            result = await mixed_cart_stage(
                clients,
                ["synthetic"] * 4,
                selection,
                ["/public"],
                rounds,
                fault=ActiveSearchFault(proxy, clients[0], "/search")
                if active
                else None,
            )
        good = fault is None or (fault == "search_affects_write" and not active)
        assert proxy.online
        assert result["passed"] is good
        if good:
            if active:
                assert result["active_fault"]["verified_cart_writers_during_fault"] == 4
                assert result["active_fault"]["outage_status"] == 503
                assert result["active_fault"]["recovery_attempts"] == [200]
            assert result["requests"]["cart_write"]["status"] == {"200": 4 * rounds}
            assert result["requests"]["stale_write"]["status"] == {"409": 4}
            assert sum(r["completed"] for r in result["requests"].values()) == 4 * (
                4 * rounds + 3
            )
        else:
            assert any(not row["passed"] for row in result["outcomes"])

    asyncio.run(check())
