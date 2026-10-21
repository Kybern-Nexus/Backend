from uuid import UUID
from typing import Literal
from api.modules.catalog.schemas import Money
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_epoch: int = Field(strict=True, ge=1)
    decision_id: UUID | None = None
    review_id: UUID | None = None
    seller_total_minor: Money | None = None
    conditions: str = Field(default="", max_length=1000)
    conditions_confirmed: Literal[True] | None = None

    @field_validator("conditions_confirmed", mode="before")
    @classmethod
    def strict_confirmation(cls, value):
        if value is not None and value is not True:
            raise ValueError("Explicit seller confirmation is required")
        return value

    @model_validator(mode="after")
    def source(self):
        if (
            sum(
                v is not None
                for v in (self.decision_id, self.review_id, self.seller_total_minor)
            )
            != 1
        ):
            raise ValueError(
                "Select one pricing decision, seller approval or explicit seller price"
            )
        if (
            self.review_id or self.seller_total_minor is not None
        ) and self.conditions_confirmed is not True:
            raise ValueError("Seller must confirm the exact conditions and price")
        if self.decision_id and self.conditions_confirmed is not None:
            raise ValueError("A pricing decision cannot authorize seller conditions")
        if self.conditions and self.seller_total_minor is None:
            raise ValueError("Approved or automatic conditions cannot be replaced")
        return self


class Accept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary_token: str = Field(min_length=1, max_length=4096)
    confirmed: Literal[True]
    delivery_terms_acknowledged: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def explicit(cls, data):
        if isinstance(data, dict) and (
            data.get("confirmed") is not True
            or data.get("delivery_terms_acknowledged") is not True
        ):
            raise ValueError(
                "Explicit summary and delivery acknowledgement are required"
            )
        return data
