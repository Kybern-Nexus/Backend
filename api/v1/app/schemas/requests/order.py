#!/usr/bin/python3


from typing import List, Optional

from pydantic import BaseModel
from uuid import UUID

from ...models.order_model import OrderStatus


# Pydantic schemas for request and response
class Item(BaseModel):
    name: str
    price: float
    product_id: str


class OrderCreate(BaseModel):
    user_id: Optional[str] = None
    total_amount: float
    delivery_address: str
    payment_details: dict
    items: List[Item]  # List of items with name, id and price


class OrderRead(BaseModel):
    order_id: UUID
    customer_id: UUID
    items: List[Item]
    total_price: float
    status: OrderStatus
