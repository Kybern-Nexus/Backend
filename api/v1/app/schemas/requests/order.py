#!/usr/bin/python3

from datetime import datetime
from typing import List, Optional, Dict
from decimal import Decimal

from pydantic import BaseModel, UUID4, Field, model_validator
# from uuid import UUID

from ...models.order_model import OrderStatus, PaymentStatus

from ...models.enums import CancellationReasonEnum


# Pydantic schemas for request and response
class Item(BaseModel):
    name: str
    price: float
    product_id: UUID4  # Use UUID4 for validation

class OrderCreate(BaseModel):
    # user_id: Optional[str] = None
    total_amount: float
    delivery_address: str
    payment_details: dict
    payment_status: PaymentStatus
    items: List[Dict[str, str | int]]
    order_status: str = "pending"  # Default value
    delivery_status: str = "pending"  # Default value
    is_cancelled: bool = False  # New field with a default value
    is_deleted: bool = False



class OrderRead(BaseModel):
    order_id: UUID4
    customer_id: UUID4
    items: List[Item]
    total_price: float
    status: OrderStatus

class CancelOrderRequest(BaseModel):
    reason: CancellationReasonEnum = Field(..., description="Reason for order cancellation")
    other_reason: Optional[str] = Field(None, description="Custom reason if 'Other' is selected")

    @model_validator(mode='after')
    def validate_other_reason(cls, model):
        if model.reason == CancellationReasonEnum.OTHER:
            if not model.other_reason:
                raise ValueError("Please provide a reason when selecting 'Other'.")
        else:
            if model.other_reason:
                raise ValueError("Custom reason should only be provided when 'Other' is selected.")
        return model


class OrderResponse(BaseModel):
    order_id: UUID4
    total_amount: Decimal
    delivery_address: str
    items: dict
    created_at: datetime
    order_status: str
    is_cancelled: bool
    cancellation_reason: Optional[str] = None

    @model_validator(mode='after')
    def hide_cancellation_reason(cls, model):
        if not model.is_cancelled:
            model.cancellation_reason = None
        return model

