"""Explicit seller facts; missing fee/timing is never inferred as free/fast."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from api.modules.catalog.precision import MAX_MONEY

State = Literal[
    "Abia",
    "Adamawa",
    "Akwa Ibom",
    "Anambra",
    "Bauchi",
    "Bayelsa",
    "Benue",
    "Borno",
    "Cross River",
    "Delta",
    "Ebonyi",
    "Edo",
    "Ekiti",
    "Enugu",
    "FCT",
    "Gombe",
    "Imo",
    "Jigawa",
    "Kaduna",
    "Kano",
    "Katsina",
    "Kebbi",
    "Kogi",
    "Kwara",
    "Lagos",
    "Nasarawa",
    "Niger",
    "Ogun",
    "Ondo",
    "Osun",
    "Oyo",
    "Plateau",
    "Rivers",
    "Sokoto",
    "Taraba",
    "Yobe",
    "Zamfara",
]
Fee = Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Pickup(Input):
    enabled: bool = False
    physical_location_confirmed: bool = False
    address: str = Field(default="", max_length=500)
    fee_minor: Fee | None = None
    ready_within_days: int | None = Field(default=None, ge=1, le=7)
    instructions: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def physical(self):
        if self.enabled and (
            not self.physical_location_confirmed or len(self.address) < 8
        ):
            raise ValueError("Pickup requires a confirmed physical collection address")
        return self


class Delivery(Input):
    enabled: bool = False
    coverage: Literal["states", "nationwide"] = "states"
    states: list[State] = Field(default_factory=list, max_length=37)
    fee_minor: Fee | None = None
    dispatch_within_days: int | None = Field(default=None, ge=1, le=7)
    estimated_min_days: int | None = Field(default=None, ge=1, le=60)
    estimated_max_days: int | None = Field(default=None, ge=1, le=60)
    instructions: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def coverage_and_timing(self):
        if len(set(self.states)) != len(self.states):
            raise ValueError("Choose each delivery state once")
        if self.enabled and self.coverage == "states" and not self.states:
            raise ValueError("Choose delivery coverage before enabling delivery")
        if self.coverage == "nationwide" and self.states:
            raise ValueError("Nationwide coverage does not need a separate state list")
        if (self.estimated_min_days is None) != (self.estimated_max_days is None):
            raise ValueError("Supply both delivery estimate bounds or leave both unset")
        if (
            self.estimated_min_days is not None
            and self.estimated_min_days > self.estimated_max_days
        ):
            raise ValueError("Delivery estimate bounds are reversed")
        return self


class Terms(Input):
    pickup: Pickup = Field(default_factory=Pickup)
    delivery: Delivery = Field(default_factory=Delivery)


class Update(Terms):
    expected_revision: int = Field(ge=0)
    business_hours: dict[str, list[str] | None] | None = None
    expected_business_hours: dict[str, list[str] | None] | None = None

    @field_validator("business_hours", "expected_business_hours")
    @classmethod
    def valid_business_hours(cls, value):
        from api.v1.app.store.schemas.requests.store import hours

        return hours(value) if value is not None else value


class Address(Input):
    recipient: str = Field(min_length=2, max_length=100)
    phone: str = Field(pattern=r"^\+?[0-9]{7,15}$")
    line: str = Field(min_length=8, max_length=300)
    landmark: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: State
    country: Literal["NG"] = "NG"


class Choice(Input):
    method: Literal["pickup", "delivery"]
    expected_settings_revision: int = Field(ge=0)
    expected_fee_minor: Fee | None = None
    address: Address | None = None
    shipping_quote_id: UUID | None = None
    shipping_option_id: UUID | None = None

    @model_validator(mode="after")
    def address_for_delivery(self):
        if self.method == "delivery" and self.address is None:
            raise ValueError("Delivery requires a recipient address")
        if self.method == "pickup" and (
            self.address is not None
            or self.shipping_quote_id is not None
            or self.shipping_option_id is not None
        ):
            raise ValueError("A recipient delivery address is not needed for pickup")
        if (self.shipping_quote_id is None) != (self.shipping_option_id is None):
            raise ValueError("Select both a shipping quote and courier option")
        return self
