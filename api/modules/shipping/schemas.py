from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    acknowledged: StrictBool


class Address(Command):
    purpose: Literal["origin", "destination"]
    label: str = Field(min_length=2, max_length=80)
    line: str = Field(min_length=8, max_length=300)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: Literal["NG"] = "NG"
    phone: str = Field(pattern=r"^(?:\+234|0)[789][01][0-9]{8}$", repr=False)


Measure = Annotated[Decimal, Field(gt=0, le=1000, max_digits=10, decimal_places=3)]


class PackageItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=2, max_length=300)
    unit_weight_kg: Measure
    unit_amount_minor: int = Field(strict=True, ge=1, le=9007199254740991)
    quantity: int = Field(strict=True, ge=1, le=1000)


class Dimensions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    length: Measure
    width: Measure
    height: Measure


class Quote(Command):
    origin_id: UUID
    destination_id: UUID
    category_id: int = Field(strict=True, ge=1, le=2147483647)
    pickup_date: date
    package_items: list[PackageItem] = Field(min_length=1, max_length=20)
    dimensions_cm: Dimensions
    service_type: Literal["pickup", "dropoff"] = "pickup"


class Book(Command):
    option_id: UUID
    expected_wallet_debit_minor: int = Field(strict=True, ge=0, le=9007199254740991)
    order_id: UUID | None = None


class CheckoutAddress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    recipient: str = Field(min_length=2, max_length=100)
    phone: str = Field(pattern=r"^(?:\+234|0)[789][01][0-9]{8}$", repr=False)
    line: str = Field(min_length=8, max_length=300)
    landmark: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: Literal["NG"] = "NG"


class CheckoutRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    store_id: UUID
    address: CheckoutAddress
    item_keys: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
