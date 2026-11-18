from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from api.modules.catalog.schemas import Positive, Money
from .fulfilment_schemas import Choice
from api.modules.catalog.precision import MAX_MONEY


class PutItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    product_id: UUID
    variant_id: UUID
    unit_id: UUID
    quantity: Positive
    agreement_id: UUID | None = None


class AddAgreement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)


class PrepareCheckout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    store_id: UUID
    expected_revision: int = Field(ge=0)
    expected_totals: dict[UUID, Money] = Field(min_length=1, max_length=100)
    fulfilment: Choice | None = None

    store_credit_minor: int = Field(default=0, strict=True, ge=0, le=MAX_MONEY)
    apply_promotion: bool = False
    expected_promotion_revision: int | None = Field(default=None, strict=True, ge=0)
    expected_discount_minor: int | None = Field(
        default=None, strict=True, ge=0, le=MAX_MONEY
    )

    @model_validator(mode="after")
    def promotion_expectations(self):
        if self.apply_promotion:
            if (
                self.expected_promotion_revision is None
                or self.expected_discount_minor is None
            ):
                raise ValueError(
                    "Review the promotion amount and revision before applying it"
                )
        elif (
            self.expected_promotion_revision is not None
            or self.expected_discount_minor is not None
        ):
            raise ValueError("Promotion expectations require explicit application")
        return self
