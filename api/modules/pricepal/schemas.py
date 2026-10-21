from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from api.modules.catalog.schemas import Money


class Evaluate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_epoch: int = Field(ge=1, strict=True)
    policy_token: str = Field(min_length=1, max_length=100)
    bid_total_minor: Money | None = None
    ready_if_approved: bool = Field(default=False, strict=True)
    consent_to_wait: bool = Field(default=False, strict=True)
