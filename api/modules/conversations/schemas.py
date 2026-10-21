from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
from api.modules.catalog.schemas import Positive, Money


class Input(BaseModel):
    @field_validator("consent_to_wait", "confirmed", mode="before", check_fields=False)
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation is required")
        return value

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Rules(Input):
    priorities: list[
        Literal[
            "protect_margin", "close_sales", "new_customers", "loyalty", "larger_orders"
        ]
    ] = Field(
        default_factory=lambda: ["protect_margin", "close_sales"],
        min_length=1,
        max_length=5,
    )
    style: Literal["balanced", "firm", "flexible"] = "balanced"
    automatic_sales: bool = True
    below_minimum_review_bps: int = Field(default=0, ge=0, le=10000, strict=True)
    handback_minutes: int = Field(default=10, ge=1, le=1440, strict=True)
    stock_policy: Literal["payment", "agreement_reservation"] = "payment"
    reservation_minutes: int = Field(default=30, ge=1, le=1440, strict=True)
    offer_hours: Literal[24] = 24
    # Product-scoped base units; null keeps quantity incentives disabled.
    large_order_minimum_base: Positive | None = None

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.priorities)) != len(self.priorities):
            raise ValueError("Choose each priority once")
        return self


class PolicyWrite(Input):
    expected_version: int = Field(ge=0)
    product_id: UUID | None = None
    rules: Rules

    @model_validator(mode="after")
    def product_quantity_threshold(self):
        if self.rules.large_order_minimum_base is not None and self.product_id is None:
            raise ValueError("Set quantity incentives on an individual product")
        return self


class RelationshipCreate(Input):
    store_id: UUID


class Start(Input):
    product_id: UUID
    variant_id: UUID
    unit_id: UUID
    quantity: Positive


class MessageCreate(Input):
    client_id: UUID
    text: str = Field(min_length=1, max_length=8000)
    negotiation_id: UUID | None = None
    expected_epoch: int | None = Field(default=None, ge=1)


class Control(Input):
    expected_epoch: int = Field(ge=1)
    action: Literal["takeover", "manual", "resume", "close"]


class ReviewRequest(Input):
    expected_epoch: int = Field(ge=1)
    consent_to_wait: Literal[True]


class ReviewDecision(Input):
    expected_epoch: int = Field(ge=1)
    decision: Literal["approve", "decline"]
    confirmed: Literal[True]
    total_minor: Money | None = None
    conditions: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def amount(self):
        if self.decision == "approve" and self.total_minor is None:
            raise ValueError("Confirm the exact total for this quantity")
        if self.decision == "decline" and (
            self.total_minor is not None or self.conditions
        ):
            raise ValueError("Decline cannot authorize terms")
        return self


class FactCreate(Input):
    source_message_id: UUID
    kind: Literal["preference", "reported_claim"]
    text: str = Field(min_length=1, max_length=1000)
