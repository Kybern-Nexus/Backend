"""The discovery boundary cannot use production keys, leak payloads or submit writes."""

import json

import httpx
import pytest

from api.infrastructure.shipbubble import SandboxConfig, probe


@pytest.mark.parametrize(
    "key,base",
    [
        ("sb_prod_forbidden", "https://api.shipbubble.com/v1"),
        ("sb_sandbox_synthetic", "https://example.invalid/v1"),
        ("sb_sandbox_synthetic", "http://api.shipbubble.com/v1"),
        ("sb_sandbox_synthetic", "https://api.shipbubble.com/v1?redirect=1"),
        ("sb_sandbox_", "https://api.shipbubble.com/v1"),
    ],
)
def test_unsafe_config_is_rejected(key, base):
    with pytest.raises(ValueError):
        SandboxConfig(key, base)


def test_only_two_gets_and_no_credentials_wallet_values_or_payload_in_summary():
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["authorization"] == "Bearer sb_sandbox_synthetic"
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": [{"name": "PRIVATE_TEST_FIXTURE"}]
                if request.url.path.endswith("/couriers")
                else {"balance": 123456, "account": "PRIVATE_ACCOUNT"},
            },
        )

    cfg = SandboxConfig("sb_sandbox_synthetic")
    result = probe(cfg, transport=httpx.MockTransport(respond))
    assert result["read_access_verified"] and result["sandbox_courier_count"] == 1
    assert [r.url.path for r in requests] == [
        "/v1/shipping/couriers",
        "/v1/shipping/wallet/balance",
    ]
    assert result["booking_execution_enabled"] is False
    assert result["live_serviceability_verified"] is False
    assert "PRIVATE" not in json.dumps(result) and "123456" not in json.dumps(result)
    assert "sb_sandbox_synthetic" not in repr(cfg) + json.dumps(result)


@pytest.mark.parametrize(
    "status,payload",
    [
        (401, {"status": "failed"}),
        (200, {"status": "failed", "data": []}),
        (200, {"status": "success", "data": "unexpected"}),
        (302, {"status": "success", "data": []}),
    ],
)
def test_http_failure_or_unexpected_success_shape_is_not_acceptance(status, payload):
    result = probe(
        SandboxConfig("sb_sandbox_synthetic"),
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                status, json=payload, headers={"Location": "https://example.invalid"}
            )
        ),
    )
    assert not result["read_access_verified"]


def test_network_failure_does_not_export_exception_body():
    def unavailable(request):
        raise httpx.ConnectError("PRIVATE_NETWORK_DETAILS", request=request)

    result = probe(
        SandboxConfig("sb_sandbox_synthetic"),
        transport=httpx.MockTransport(unavailable),
    )
    assert not result["read_access_verified"] and "PRIVATE" not in json.dumps(result)


@pytest.mark.parametrize("prefix,environment", [("sb_sandbox_", "sandbox"), ("sb_prod_", "live")])
def test_runtime_supports_both_key_modes_with_the_shared_provider_origin(prefix, environment):
    from api.infrastructure.shipbubble import ShipbubbleConfig

    configured = ShipbubbleConfig(prefix + "synthetic")
    assert configured.environment == environment
    assert "synthetic" not in repr(configured)
