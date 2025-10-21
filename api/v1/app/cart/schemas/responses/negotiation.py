from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import Optional, List
from api.v1.app.enums.enums import NegotiationStatus


class NegotiationBidResponse(BaseModel):
    bid_id: UUID = Field(..., description="Unique identifier for the negotiation bid.")
    negotiation_id: UUID = Field(
        ..., description="Unique identifier for the negotiation this bid belongs to."
    )
    sender_id: UUID = Field(
        ..., description="Unique identifier for the user who sent the bid."
    )
    offer_price: int = Field(..., description="Offer price made in the bid.")
    is_auto_generated: bool = Field(
        ..., description="Indicates if the bid was auto-generated."
    )
    created_at: datetime = Field(..., description="Timestamp when the bid was created.")

    class Config:
        from_attributes = True
        use_enum_values = True


class NegotiationResponse(BaseModel):
    negotiation_id: UUID = Field(
        ..., description="Unique identifier for the negotiation."
    )
    product_id: UUID = Field(
        ...,
        description="Unique identifier for the product involved in the negotiation.",
    )
    buyer_id: UUID = Field(
        ..., description="Unique identifier for the buyer involved in the negotiation."
    )
    status: NegotiationStatus = Field(
        ..., description="Current status of the negotiation."
    )
    current_offer: Optional[int] = Field(
        None, description="Current offer price in the negotiation."
    )
    finalized_price: Optional[int] = Field(
        None, description="Final agreed price if the negotiation is concluded."
    )
    created_at: datetime = Field(
        ..., description="Timestamp when the negotiation was created."
    )
    updated_at: datetime = Field(
        ..., description="Timestamp when the negotiation was last updated."
    )
    bids: List[NegotiationBidResponse] = Field(
        ..., description="List of bid IDs associated with this negotiation."
    )

    class Config:
        from_attributes = True
        use_enum_values = True
