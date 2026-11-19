"""Read-only sandbox discovery. Does not validate live coverage or book shipments."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class ShipbubbleConfig:
    api_key: str = field(repr=False)
    base_url: str = "https://api.shipbubble.com/v1"

    def __post_init__(self):
        url = urlsplit(self.base_url)
        if (
            url.scheme != "https"
            or url.netloc != "api.shipbubble.com"
            or url.path.rstrip("/") != "/v1"
            or url.query
            or url.fragment
        ):
            raise ValueError("Shipbubble requires the official API origin")
        prefix = "sb_sandbox_" if self.api_key.startswith("sb_sandbox_") else "sb_prod_"
        if (
            not self.api_key.startswith(prefix)
            or len(self.api_key) <= len(prefix)
            or not self.api_key.isascii()
            or not self.api_key.isprintable()
            or any(c.isspace() for c in self.api_key)
        ):
            raise ValueError("A valid Shipbubble credential is required")

    @property
    def environment(self):
        return "sandbox" if self.api_key.startswith("sb_sandbox_") else "live"


@dataclass(frozen=True)
class SandboxConfig(ShipbubbleConfig):
    """The standalone read-only sandbox diagnostic remains deliberately restricted."""

    def __post_init__(self):
        super().__post_init__()
        if self.environment != "sandbox":
            raise ValueError("Shipbubble discovery requires a sandbox credential")


def probe(config: SandboxConfig, *, transport=None):
    checks = []
    count = None
    with httpx.Client(
        base_url=config.base_url.rstrip("/") + "/",
        headers={
            "Authorization": "Bearer " + config.api_key,
            "Accept": "application/json",
        },
        follow_redirects=False,
        timeout=httpx.Timeout(20, connect=5),
        transport=transport,
    ) as client:
        for name, path, expected in [
            ("couriers", "shipping/couriers", list),
            ("wallet", "shipping/wallet/balance", dict),
        ]:
            status, valid = None, False
            try:
                with client.stream("GET", path) as response:
                    status = response.status_code
                    data = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        if len(data) + len(chunk) > 524288:
                            raise ValueError("Response too large")
                        data.extend(chunk)
                    import json

                    payload = json.loads(data)
                    valid = (
                        status == 200
                        and isinstance(payload, dict)
                        and payload.get("status") == "success"
                        and isinstance(payload.get("data"), expected)
                    )
                    if name == "couriers" and valid:
                        count = len(payload["data"])
            except (httpx.HTTPError, ValueError, RecursionError):
                valid = False
            checks.append({"check": name, "http_status": status, "read_access": valid})
    return {
        "environment": "sandbox",
        "checks": checks,
        "read_access_verified": all(row["read_access"] for row in checks),
        "sandbox_courier_count": count,
        "booking_execution_enabled": False,
        "live_serviceability_verified": False,
    }
