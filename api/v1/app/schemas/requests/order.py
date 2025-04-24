#!/usr/bin/python3


from typing import List, Optional, Dict

from pydantic import BaseModel, UUID4
# from uuid import UUID

from ...models.order_model import OrderStatus, PaymentStatus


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
