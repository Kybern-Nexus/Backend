from pydantic import BaseModel
from typing import List


class CartItem(BaseModel):
    product_id: int
    name: str
    price: float
    quantity: int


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
