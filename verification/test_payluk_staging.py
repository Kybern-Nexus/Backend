import json

import httpx
import pytest

from api.infrastructure.payluk import StagingConfig, probe_staging


def config(**changes):
    return StagingConfig(**dict(secret_key="sk_test_synthetic", public_key="pk_test_synthetic", **changes))


@pytest.mark.parametrize("origin", [
    "https://api.payluk.ng", "http://staging.api.payluk.ng",
    "https://staging.api.payluk.ng.evil.example", "https://evil.example@staging.api.payluk.ng",
    "https://staging.api.payluk.ng/?token=x", "https://staging.api.payluk.ng/other",
])
def test_discovery_refuses_production_and_arbitrary_origins(origin):
    with pytest.raises(ValueError):
        config(base_url=origin)


def test_keys_are_redacted_and_live_keys_refused():
    assert "synthetic" not in repr(config())
    with pytest.raises(ValueError):
        StagingConfig("sk_live_synthetic", "pk_test_synthetic")


def test_read_only_calls_do_not_expose_financial_or_customer_data():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.headers["authorization"] == "Bearer sk_test_synthetic"
        assert "customer-id" not in request.headers
        return httpx.Response(200, json={"status": 200, "data": {"private": "sensitive_customer_and_balance"}})

    result = probe_staging(config(), transport=httpx.MockTransport(handle))
    assert result["read_access_verified"]
    assert not result["payment_execution_enabled"]
    assert [r.url.path for r in calls] == ["/v1/merchant/balance", "/v1/customers"]
    assert calls[1].url.params["limit"] == "1"
    assert "sensitive" not in json.dumps(result)


@pytest.mark.parametrize("status,body", [
    (302, b""), (401, b"secret_provider_error"), (429, b"secret_provider_error"),
    (200, b"not json"), (200, b'{"status":200}'),
    (200, b'{"status":500,"data":{}}'), (200, b"x" * 65537),
])
def test_errors_redirects_and_malformed_envelopes_never_establish_access(status, body):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=body, headers={"Location": "https://evil.example"})

    result = probe_staging(config(), transport=httpx.MockTransport(handle))
    assert not result["read_access_verified"]
    assert len(calls) == 2  # no redirect or automatic retry
    assert "secret_provider_error" not in json.dumps(result)


def test_transport_failure_does_not_echo_credentials_or_exception():
    def handle(request):
        raise httpx.ConnectError("sensitive SDK exception", request=request)

    result = probe_staging(config(), transport=httpx.MockTransport(handle))
    assert not result["read_access_verified"]
    assert "sensitive" not in json.dumps(result)


def test_financial_application_requires_capture_and_defaults_off():
    from api.infrastructure.settings import Settings
    assert not Settings().PAYLUK_STAGING_APPLY_ENABLED
    with pytest.raises(ValueError, match='application requires capture'):
        Settings(PAYLUK_STAGING_APPLY_ENABLED=True)



def test_maintenance_review_is_default_off_and_requires_capture():
    from api.infrastructure.settings import Settings
    assert Settings().PAYLUK_STAGING_REVIEW_ENABLED is False
    with pytest.raises(ValueError, match='review requires capture'):
        Settings(PAYLUK_STAGING_REVIEW_ENABLED=True)
    for count in [0, 11]:
        with pytest.raises(ValueError):
            Settings(PAYLUK_REVIEW_MAX_REVERIFICATIONS=count)
