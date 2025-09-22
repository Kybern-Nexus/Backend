#!/usr/bin/python3

from datetime import datetime
from typing import Optional, Dict, Any
from decimal import Decimal

from pydantic import BaseModel, UUID4, model_validator


class OrderResponse(BaseModel):
    order_id: UUID4
    user_id: UUID4
    total_amount: Decimal
    payment_details: Dict[str, Any]
    delivery_address: str
    # items: Dict[str, Any]  # or List[Dict[str, Any]] if it's a list
    created_at: datetime
    updated_at: datetime
    order_status: str
    delivery_status: str
    payment_status: str
    is_deleted: bool
    is_cancelled: bool
    cancellation_reason: Optional[str] = (
        None  # or Optional[Dict[str, Any]] depending on your structure
    )

    @model_validator(mode="after")
    def hide_cancellation_reason(cls, model):
        if not model.is_cancelled:
            model.cancellation_reason = None
        return model
