from typing import Literal
from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    ConfigDict,
    field_validator,
    model_validator,
)

from api.modules.commerce.fulfilment_schemas import State
from api.modules.discovery.locations import canonical_state


def hours(value):
    import re

    if len(value) > 7 or any(
        day not in {"mon", "tue", "wed", "thu", "fri", "sat", "sun"} for day in value
    ):
        raise ValueError("Use weekday keys mon through sun")
    for slot in value.values():
        if slot is not None and (
            len(slot) != 2
            or not all(
                re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", x) for x in slot
            )
            or slot[0] >= slot[1]
        ):
            raise ValueError("Hours must be [open, close] in HH:MM, or null for closed")
    return value


class StoreCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    logo_url: HttpUrl | None = None
    location: str = Field(min_length=1, max_length=250)
    store_status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"
    accepting_orders: bool = True
    merchant_presence: Literal["available", "away"] = "away"
    business_hours: dict[str, list[str] | None] = Field(default_factory=dict)
    discovery_state: State | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    _hours = field_validator("business_hours")(hours)
    _state = field_validator("discovery_state", mode="before")(canonical_state)

    @model_validator(mode="after")
    def paired_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both latitude and longitude, or leave both empty")
        return self


class StoreUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    logo_url: HttpUrl | None = None
    location: str | None = Field(default=None, min_length=1, max_length=250)
    store_status: Literal["ACTIVE", "INACTIVE"] | None = None
    accepting_orders: bool | None = None
    merchant_presence: Literal["available", "away"] | None = None
    business_hours: dict[str, list[str] | None] | None = None
    discovery_state: State | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)

    @field_validator("business_hours")
    @classmethod
    def valid_hours(cls, value):
        return hours(value) if value is not None else value

    _state = field_validator("discovery_state", mode="before")(canonical_state)

    @model_validator(mode="after")
    def paired_coordinate_update(self):
        changed = self.model_fields_set & {"latitude", "longitude"}
        if changed and changed != {"latitude", "longitude"}:
            raise ValueError("Update or clear latitude and longitude together")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both latitude and longitude, or clear both")
        return self
