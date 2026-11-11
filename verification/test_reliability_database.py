"""Uncertain writes must be reconciled before retry, with owned lock cleanup."""

import asyncio
from uuid import uuid4

import httpx
import pytest

from scripts.reliability_database import LocalCartLock, database_write_fault


@pytest.mark.parametrize(
    "host,name,email",
    [
        (
            "production.example",
            "backend_verify",
            "browser-buyer-" + str(uuid4()) + "@example.com",
        ),
        ("localhost", "production", "browser-buyer-" + str(uuid4()) + "@example.com"),
        ("localhost", "backend_verify", "real-user@example.com"),
    ],
)
def test_lock_rejects_nonisolated_targets_before_connect(
    monkeypatch, host, name, email
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unsafe target must not connect")

    monkeypatch.setattr("psycopg2.connect", forbidden)
    with pytest.raises(ValueError):
        LocalCartLock({"DB_HOST": host, "DB_NAME": name}, str(uuid4()), email)


@pytest.mark.parametrize("fault", [None, "wrong_status", "committed_before_error"])
def test_write_fault_reconciles_before_retry_and_always_restores_owned_resources(fault):
    import json

    async def check():
        entered, cut = asyncio.Event(), asyncio.Event()
        selection = {"product_id": "p", "variant_id": "v", "unit_id": "u"}
        current = {
            "revision": 2,
            "stores": [{"items": [dict(selection, quantity="2")]}],
        }
        calls = []

        class Lock:
            acquired = False
            closed = False

            def acquire(self):
                self.acquired = True

            def blocked(self):
                return entered.is_set()

            def close(self):
                self.acquired = False
                self.closed = True

        class Proxy:
            online = True

            def cut(self):
                self.online = False
                cut.set()

        lock, proxy = Lock(), Proxy()

        async def route(request):
            nonlocal current
            if request.method == "PUT":
                calls.append("PUT")
                body = json.loads(request.content)
                if lock.acquired:
                    entered.set()
                    await cut.wait()
                    if fault == "committed_before_error":
                        current = {
                            "revision": 3,
                            "stores": [{"items": [dict(selection, quantity="1")]}],
                        }
                    return httpx.Response(500 if fault == "wrong_status" else 503)
                if current["stores"][0]["items"][0]["quantity"] != body["quantity"]:
                    current = {
                        "revision": 3,
                        "stores": [
                            {"items": [dict(selection, quantity=body["quantity"])]}
                        ],
                    }
            return httpx.Response(200, json=current)

        report = {}
        async with httpx.AsyncClient(
            base_url="http://synthetic.test", transport=httpx.MockTransport(route)
        ) as client:
            if fault:
                with pytest.raises(AssertionError):
                    await database_write_fault(
                        client, "synthetic", selection, lock, proxy, report
                    )
                assert not report["passed"]
                assert calls == ["PUT"], (
                    "Uncertain mutation must never be blindly retried"
                )
            else:
                await database_write_fault(
                    client, "synthetic", selection, lock, proxy, report
                )
                assert report["passed"] and report["reconciled_unchanged"]
                assert calls == ["PUT", "PUT", "PUT"]
        assert proxy.online and lock.closed

    asyncio.run(check())


@pytest.mark.integration
@pytest.mark.parametrize("status", [200, 503])
def test_response_drop_requires_real_upstream_success_and_no_second_mutation(
    monkeypatch, status
):
    import json
    from urllib.parse import urlsplit

    from scripts.reliability_database import committed_response_loss

    async def check():
        selection = {"product_id": "p", "variant_id": "v", "unit_id": "u"}
        current = {
            "revision": 2,
            "stores": [{"items": [dict(selection, quantity="2")]}],
        }
        forwarded = []

        class Upstream:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def put(self, url, content, headers):
                nonlocal current
                forwarded.append(url)
                if status == 200:
                    body = json.loads(content)
                    current = {
                        "revision": 3,
                        "stores": [
                            {"items": [dict(selection, quantity=body["quantity"])]}
                        ],
                    }
                return httpx.Response(status, json=current)

        class Caller:
            async def get(self, path):
                return httpx.Response(200, json=current)

            async def put(self, path, headers, json):
                if path.startswith("http:"):
                    import json as codec

                    payload = codec.dumps(json).encode()
                    reader, writer = await asyncio.open_connection(
                        "127.0.0.1", urlsplit(path).port
                    )
                    try:
                        writer.write(
                            (
                                "PUT /api/v1/commerce/cart/items HTTP/1.1\r\nCookie: synthetic=only\r\nX-CSRF-Token: synthetic\r\nOrigin: http://127.0.0.1:3011\r\nContent-Type: application/json\r\nContent-Length: "
                                + str(len(payload))
                                + "\r\n\r\n"
                            ).encode()
                            + payload
                        )
                        await writer.drain()
                        assert await reader.read() == b"", (
                            "Response must actually be dropped"
                        )
                    finally:
                        writer.close()
                        await writer.wait_closed()
                    raise httpx.RemoteProtocolError("Synthetic lost response")
                assert current["revision"] == 3
                assert json["expected_revision"] == 2
                return httpx.Response(200, json=current)

        monkeypatch.setattr(httpx, "AsyncClient", Upstream)
        report = {}
        if status == 200:
            await committed_response_loss(Caller(), "synthetic", selection, report)
            assert report["passed"] and report["reconciled_committed"]
            assert current["revision"] == 3
        else:
            with pytest.raises(AssertionError):
                await committed_response_loss(Caller(), "synthetic", selection, report)
            assert not report["passed"]
        assert len(forwarded) == 1

    asyncio.run(check())
