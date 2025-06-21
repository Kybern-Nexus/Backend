from pydantic import BaseModel
from typing import List
from uuid import UUID


class CartItem(BaseModel):
    user_id: UUID
    product_id: UUID
    product_name: str
    store_id: UUID
    store_name: str
    quantity: int = 0
    price: float = 0.0
    seller_id: str


class Cart(BaseModel):
    items: List[CartItem]





# from pydantic import BaseModel
#
#
# class CartItem(BaseModel):
#     user_id: str
#     product_id: str
#     product_name: str
#     store_id: str
#     store_name: str
#     quantity: int
#     price: float
#
