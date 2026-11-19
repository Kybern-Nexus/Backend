"""Shipping contract: no booking or financial operations in this preparation adapter."""

from typing import Protocol


class ShippingUnavailable(RuntimeError):
    def __init__(self, status=None, retry_after=30):
        super().__init__("Shipping provider unavailable")
        self.status = status
        self.retry_after = max(1, min(3600, retry_after))


class PreparationAdapter(Protocol):
    async def categories(self) -> list: ...
    async def validate_address(self, body: dict) -> dict: ...
    async def rates(self, body: dict) -> dict: ...
    async def close(self): ...


class BookingAdapter(PreparationAdapter, Protocol):
    async def book(self, body: dict) -> dict: ...
    async def shipment(self, provider_reference: str) -> dict: ...
