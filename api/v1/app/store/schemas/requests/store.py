from typing import Literal
from pydantic import BaseModel, Field, HttpUrl, ConfigDict, field_validator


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
    discovery_state: str | None = Field(default=None, max_length=50)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    _hours = field_validator("business_hours")(hours)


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
    discovery_state: str | None = Field(default=None, max_length=50)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("business_hours")
    @classmethod
    def valid_hours(cls, value):
        return hours(value) if value is not None else value
