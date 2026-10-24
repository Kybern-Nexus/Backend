from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from api.modules.catalog.schemas import Positive, Money
from .fulfilment_schemas import Choice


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
