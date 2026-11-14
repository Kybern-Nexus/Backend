"""Staging customer contract. Callers must fence creates durably before I/O."""

import json
import re
from dataclasses import dataclass, field

import httpx

from api.infrastructure.payluk import StagingConfig


class PaylukUnavailable(RuntimeError):
    def __init__(self):
        super().__init__("Payluk operation requires reconciliation")


@dataclass(frozen=True, repr=False)
class CustomerProfile:
    firstname: str
    lastname: str
    email: str
    phone: str

    def __post_init__(self):
        if (
            not self.firstname.strip()
            or not self.lastname.strip()
            or len(self.firstname) > 50
            or len(self.lastname) > 50
            or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", self.email)
            or len(self.email) > 100
        ):
            raise ValueError("Invalid customer profile")
        normalized = self.phone.removeprefix("+")
        if normalized.startswith("234"):
            normalized = "0" + normalized[3:]
        elif len(normalized) == 10:
            normalized = "0" + normalized
        if not re.fullmatch(r"0[789][01][0-9]{8}", normalized):
            raise ValueError("Invalid Nigerian customer phone")
        object.__setattr__(self, "phone", normalized)
        object.__setattr__(self, "email", self.email.strip().lower())

    def body(self):
        return {
            "firstname": self.firstname,
            "lastname": self.lastname,
            "email": self.email,
            "phone": self.phone,
            "countryId": "NG",
        }


@dataclass(frozen=True)
class CustomerIdentity:
    customer_id: str = field(repr=False)
    active: bool
    can_buy: bool
    can_sell: bool


class StagingCustomers:
    def __init__(self, config: StagingConfig, *, transport=None):
        self.client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            headers={"Authorization": "Bearer " + config.secret_key},
            timeout=httpx.Timeout(20, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def close(self):
        self.client.close()

    def _request(self, method, path, *, absent_lookup=False, **kwargs):
        try:
            with self.client.stream(method, path, **kwargs) as response:
                if response.status_code not in {200, 201} and not (
                    absent_lookup and response.status_code == 400
                ):
                    raise PaylukUnavailable()
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=4096):
                    body.extend(chunk)
                    if len(body) > 65536:
                        raise PaylukUnavailable()
                payload = json.loads(body)
                # Observed staging contract (2026-11-13): an email lookup with
                # no match returns this exact 400 envelope instead of an empty
                # documented page. Other 400s remain uncertain, never absence.
                if (
                    absent_lookup
                    and response.status_code == 400
                    and isinstance(payload, dict)
                    and payload.get("status") is False
                    and payload.get("message") == "No customer found with the provided email"
                ):
                    return {"data": [], "pagination": {"count": 0, "isLastPage": True}}
                if response.status_code not in {200, 201}:
                    raise PaylukUnavailable()
                if (
                    not isinstance(payload, dict)
                    or type(payload.get("status")) is not int
                    or payload["status"] not in {200, 201}
                    or not isinstance(payload.get("data"), dict)
                ):
                    raise PaylukUnavailable()
                return payload["data"]
        except (httpx.HTTPError, ValueError):
            # No provider body, profile or request object in caller diagnostics.
            raise PaylukUnavailable() from None

    @staticmethod
    def _identity(data, profile):
        try:
            observed = CustomerProfile(
                firstname=data["firstname"], lastname=data["lastname"],
                email=data["email"], phone=data["phone"],
            )
            customer_id = data["customerId"]
            permissions = data["permissions"]
            if (
                observed.email != profile.email
                or observed.phone != profile.phone
                or observed.firstname != profile.firstname
                or observed.lastname != profile.lastname
                or not isinstance(customer_id, str)
                or not re.fullmatch(r"[a-fA-F0-9]{24}", customer_id)
                or type(permissions["canBuy"]) is not bool
                or type(permissions["canSell"]) is not bool
                or data["status"] not in {"active", "blocked"}
            ):
                raise PaylukUnavailable()
            return CustomerIdentity(
                customer_id, data["status"] == "active",
                permissions["canBuy"], permissions["canSell"],
            )
        except (KeyError, TypeError, AttributeError, ValueError):
            raise PaylukUnavailable() from None

    def lookup(self, profile: CustomerProfile) -> CustomerIdentity | None:
        data = self._request(
            "GET", "/v1/customers", absent_lookup=True, params={"email": profile.email}
        )
        rows = data.get("data")
        pagination = data.get("pagination")
        if (
            not isinstance(rows, list)
            or not isinstance(pagination, dict)
            or type(pagination.get("count")) is not int
            or pagination["count"] != len(rows)
            or len(rows) > 1
            or pagination.get("isLastPage") is not True
        ):
            raise PaylukUnavailable()
        return self._identity(rows[0], profile) if rows else None

    def create_once(self, profile: CustomerProfile) -> CustomerIdentity:
        # No retries, including validation failures: the API has no documented
        # idempotency key. A timeout must be followed by lookup, never blind POST.
        return self._identity(
            self._request("POST", "/v1/customer/create", json=profile.body()), profile
        )

    def verify(self, identity: CustomerIdentity, profile: CustomerProfile):
        if not re.fullmatch(r"[a-fA-F0-9]{24}", identity.customer_id):
            raise ValueError("Invalid customer reference")
        observed = self._identity(
            self._request("GET", "/v1/customer/get/" + identity.customer_id), profile
        )
        if observed.customer_id != identity.customer_id:
            raise PaylukUnavailable()
        return observed
