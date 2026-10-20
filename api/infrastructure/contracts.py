"""Capability-oriented ports; concrete provider SDKs stay in adapters.

These contracts do not certify a financial/delivery partner. Composition must
supply independently validated capabilities before enabling sensitive workflows.
"""

from dataclasses import dataclass
from typing import Protocol, Mapping, Sequence, Any


class CapabilityUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class ProviderCapabilities:
    name: str
    supported: frozenset[str]

    def require(self, *capabilities: str) -> None:
        if not set(capabilities) <= self.supported:
            raise CapabilityUnavailable("Required provider capability is unavailable")


class SearchPort(Protocol):
    async def search(
        self, query: str, *, store_id: str | None, limit: int
    ) -> Sequence[Mapping[str, Any]]: ...
    async def upsert(
        self, document_id: str, document: Mapping[str, Any], *, version: int
    ) -> None: ...
    async def delete(self, document_id: str, *, version: int) -> None: ...


class TaskPublisher(Protocol):
    async def publish(
        self, event_id: str, event_type: str, payload: Mapping[str, Any]
    ) -> None: ...


class ObjectStoragePort(Protocol):
    async def put(
        self, key: str, body: bytes, content_type: str, *, visibility: str
    ) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def signed_read_url(self, key: str, *, expires_seconds: int) -> str: ...


class NotificationPort(Protocol):
    async def send(
        self,
        recipient_id: str,
        template: str,
        data: Mapping[str, Any],
        *,
        idempotency_key: str,
    ) -> str: ...


class PaymentPort(Protocol):
    capabilities: ProviderCapabilities

    async def initialize(
        self, order_id: str, amount_minor: int, currency: str, *, idempotency_key: str
    ) -> str: ...
    async def verify(self, reference: str) -> Mapping[str, Any]: ...


class FundsPort(Protocol):
    capabilities: ProviderCapabilities

    async def hold(
        self,
        allocation_id: str,
        amount_minor: int,
        currency: str,
        *,
        idempotency_key: str,
    ) -> str: ...
    async def release(self, allocation_id: str, *, idempotency_key: str) -> str: ...
    async def refund(
        self, allocation_id: str, amount_minor: int, *, idempotency_key: str
    ) -> str: ...


def require_marketplace_funds(provider: FundsPort) -> None:
    provider.capabilities.require(
        "partner_custody", "item_level_holds", "idempotency", "reconciliation"
    )
