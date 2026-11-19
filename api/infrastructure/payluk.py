"""Read-only Payluk staging discovery. Not a payment or settlement adapter."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

import httpx


@dataclass(frozen=True)
class PaylukConfig:
    """Shared runtime credentials; key mode selects reviewed provider origins."""

    secret_key: str = field(repr=False)
    public_key: str = field(repr=False)
    base_url: str | None = None
    checkout_base_url: str | None = None

    @property
    def environment(self):
        return "test" if self.secret_key.startswith("sk_test_") else "live"

    def __post_init__(self):
        mode = None
        for candidate in ("test", "live"):
            if self.secret_key.startswith(f"sk_{candidate}_"):
                mode = candidate
        if mode is None:
            raise ValueError("Invalid Payluk credential mode")
        for key, prefix in ((self.secret_key, f"sk_{mode}_"), (self.public_key, f"pk_{mode}_")):
            if (not key.startswith(prefix) or len(key) <= len(prefix)
                    or not key.isascii() or not key.isprintable()
                    or any(c.isspace() for c in key)):
                raise ValueError("Payluk keys must have matching valid environments")
        origins = (
            ("base_url", "https://staging.api.payluk.ng" if mode == "test" else "https://api.payluk.ng"),
            ("checkout_base_url", "https://staging.live.payluk.ng" if mode == "test" else "https://live.payluk.ng"),
        )
        for name, expected in origins:
            value = getattr(self, name)
            if value is None:
                object.__setattr__(self, name, expected)
            elif value not in (expected, expected + "/"):
                raise ValueError("Payluk endpoint does not match credential environment")


@dataclass(frozen=True)
class StagingConfig(PaylukConfig):
    """Compatibility config for explicitly test-only diagnostic commands."""

    base_url: str = "https://staging.api.payluk.ng"
    checkout_base_url: str = "https://staging.live.payluk.ng"

    def __post_init__(self):
        super().__post_init__()
        if self.environment != "test":
            raise ValueError("Payluk discovery requires test keys")

    @classmethod
    def from_mapping(cls, values: Mapping[str, str]):
        return cls(
            secret_key=values.get("PAYLUK_SECRET_KEY", ""),
            public_key=values.get("PAYLUK_PUBLIC_KEY", ""),
            base_url=values.get("PAYLUK_API_BASE_URL", "https://staging.api.payluk.ng"),
            checkout_base_url=values.get("PAYLUK_CHECKOUT_BASE_URL", "https://staging.live.payluk.ng"),
        )


def probe_staging(config: StagingConfig, *, transport=None) -> dict:
    """Only return allowlisted metadata; never account, balance or customer data.

    No customer-id header: both probes are merchant-wide. No automatic retries
    or redirects, so credentials cannot follow an untrusted Location header.
    An HTTP success proves read access, not money movement capabilities.
    """
    checks = []
    with httpx.Client(
        base_url=config.base_url.rstrip("/"),
        headers={"Authorization": "Bearer " + config.secret_key, "Accept": "application/json"},
        timeout=httpx.Timeout(20, connect=5),
        follow_redirects=False,
        transport=transport,
    ) as client:
        for name, path in [
            ("merchant_balance", "/v1/merchant/balance"),
            ("merchant_customers", "/v1/customers?page=1&limit=1"),
        ]:
            result = {"check": name, "read_access": False}
            try:
                with client.stream("GET", path) as response:
                    result["http_status"] = response.status_code
                    # Readiness does not require retaining or parsing PII.
                    # Require the documented JSON envelope status, and bound
                    # decompressed bytes before materializing the response.
                    body = bytearray()
                    if response.status_code == 200:
                        for chunk in response.iter_bytes(chunk_size=4096):
                            body.extend(chunk)
                            if len(body) > 65536:
                                break
                        if len(body) <= 65536:
                            payload = json.loads(body)
                            result["read_access"] = (
                                isinstance(payload, dict)
                                and type(payload.get("status")) is int
                                and payload["status"] == 200
                                and "data" in payload
                            )
            except (httpx.HTTPError, ValueError):
                result["error"] = "provider_check_unavailable"
            checks.append(result)
    return {
        "environment": "staging",
        "checks": checks,
        "read_access_verified": all(check["read_access"] for check in checks),
        "payment_execution_enabled": False,
    }


def runtime_config(settings):
    """Validated runtime identity shared by every provider operation."""
    return PaylukConfig(
        settings.PAYLUK_SECRET_KEY.get_secret_value(),
        settings.PAYLUK_PUBLIC_KEY.get_secret_value(),
        settings.PAYLUK_API_BASE_URL, settings.PAYLUK_CHECKOUT_BASE_URL,
    )


def provider_environment(settings):
    return runtime_config(settings).environment
