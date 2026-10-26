from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator
from api.modules.catalog.precision import MAX_MONEY


class Promotion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    title: str = Field(default="Store promotion", min_length=1, max_length=100)
    discount_minor: int = Field(default=0, strict=True, ge=0, le=MAX_MONEY)
    scope: Literal["all", "selected"] = "all"
    product_ids: list[UUID] = Field(default_factory=list, max_length=100)
    include_negotiated: bool = False
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_terms(self):
        self.title = self.title.strip()
        if not self.title or (self.enabled and self.discount_minor == 0):
            raise ValueError("Enabled promotions need a title and positive discount")
        if len(set(self.product_ids)) != len(self.product_ids):
            raise ValueError("Select each product once")
        if self.scope == "selected" and not self.product_ids:
            raise ValueError("Select at least one eligible product")
        if self.scope == "all" and self.product_ids:
            raise ValueError("All-products scope cannot contain selected products")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("Promotion end must follow its start")
        return self


class UpdatePromotion(Promotion):
    expected_revision: int = Field(strict=True, ge=0)
