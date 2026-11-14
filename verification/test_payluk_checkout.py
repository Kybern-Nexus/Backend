import asyncio
import httpx
import pytest

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_checkout import StagingCheckout, CheckoutUnavailable


def run(handler):
    async def request():
        client = StagingCheckout(StagingConfig("sk_test_synthetic", "pk_test_synthetic"), return_origin="http://localhost:3000", transport=httpx.MockTransport(handler))
        try:
            return await client.create_session(token="PY_synthetic", buyer_id="a" * 24, reference="mp-synthetic", redirect_url="http://localhost:3000/orders")
        finally:
            await client.close()
    return asyncio.run(request())


def test_sdk_session_uses_publishable_key_only_and_masks_session_repr():
    def handle(request):
        assert request.url.host == "staging.live.payluk.ng"
        assert request.url.path == "/v1/checkout/session" and request.method == "POST"
        assert "authorization" not in request.headers
        assert b"sk_test_" not in request.content
        assert b"pk_test_synthetic" in request.content
        return httpx.Response(200, json={"session": "opaque-synthetic-session"})
    session = run(handle)
    assert session.session == "opaque-synthetic-session"
    assert "opaque" not in repr(session)


def test_observed_inactive_merchant_response_is_a_concrete_provider_block():
    with pytest.raises(CheckoutUnavailable) as error:
        run(lambda request: httpx.Response(400, json={"status": False, "message": "Merchant account is not active"}))
    assert error.value.code == "merchant_inactive"


@pytest.mark.parametrize("status,data", [(302, {}), (429, {"message": "private-bank-secret"}), (500, {}), (200, {"data": "not-a-session"})])
def test_session_failure_never_retries_redirects_or_echoes_provider_details(status, data):
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(status, json=data, headers={"Location": "https://evil.example"})
    with pytest.raises(CheckoutUnavailable) as error:
        run(handle)
    assert "private" not in str(error.value)
    assert len(calls) == 1


def test_checkout_cannot_redirect_a_buyer_to_an_unconfigured_origin():
    calls = []
    async def check():
        client = StagingCheckout(StagingConfig("sk_test_synthetic", "pk_test_synthetic"), return_origin="https://martsplaza.example", transport=httpx.MockTransport(lambda request: calls.append(request)))
        try:
            with pytest.raises(ValueError):
                await client.create_session(token="PY_synthetic", buyer_id="a" * 24, reference="synthetic", redirect_url="https://other.example/return")
        finally:
            await client.close()
    asyncio.run(check())
    assert not calls
