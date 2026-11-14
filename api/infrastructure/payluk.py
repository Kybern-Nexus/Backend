"""Read-only Payluk staging discovery. Not a payment or settlement adapter."""

import json
from dataclasses import dataclass, field
from typing import Mapping
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class StagingConfig:
    secret_key: str = field(repr=False)
    public_key: str = field(repr=False)
    base_url: str = "https://staging.api.payluk.ng"
    checkout_base_url: str = "https://staging.live.payluk.ng"

    def __post_init__(self):
        # This discovery tool must never send a credential to a production or
        # arbitrary host. Production wiring requires its own accepted contract.
        parsed = urlsplit(self.base_url)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "staging.api.payluk.ng"
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Payluk discovery requires the staging origin")
        checkout = urlsplit(self.checkout_base_url)
        if (
            checkout.scheme != "https" or checkout.netloc != "staging.live.payluk.ng"
            or checkout.path not in {"", "/"} or checkout.query or checkout.fragment
        ):
            raise ValueError("Payluk checkout requires the staging origin")
        for key, prefix in [
            (self.secret_key, "sk_test_"), (self.public_key, "pk_test_")
        ]:
            if (
                not key.startswith(prefix)
                or len(key) <= len(prefix)
                or not key.isascii()
                or not key.isprintable()
                or any(c.isspace() for c in key)
            ):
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
