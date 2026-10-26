from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from api.modules.commerce.fulfilment_schemas import State


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    location: str | None = Field(default=None, min_length=1, max_length=250)
    state: State | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    radius_km: float = Field(default=50, ge=1, le=500, allow_inf_nan=False)

    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both latitude and longitude, or clear both")
        if self.latitude is not None and (self.location or self.state):
            raise ValueError(
                "Nearby coordinates cannot be combined with a state or location"
            )
        return self


class Preferences(Scope):
    interests: list[str] = Field(default_factory=list, max_length=12)
    personalization_enabled: bool = False

    @field_validator("interests")
    @classmethod
    def valid_interests(cls, values):
        if any(not value.strip() or len(value.strip()) > 100 for value in values):
            raise ValueError("Choose interests between one and 100 characters")
        cleaned = [value.strip() for value in values]
        if len({v.casefold() for v in cleaned}) != len(cleaned):
            raise ValueError("Choose each interest once")
        return cleaned


class UpdatePreferences(Preferences):
    expected_revision: int = Field(ge=0)


class Reset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    kind: Literal["view", "like", "save"]


class MerchantLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: State | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)

    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply both latitude and longitude, or clear both")
        return self
