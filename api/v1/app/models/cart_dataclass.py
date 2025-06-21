from dataclasses import dataclass


@dataclass
class CartItemClass:
    user_id: str
    product_id: str
    product_name: str
    store_id: str
    store_name: str
    quantity: int = 0
    price: float = 0.0
    seller_id: str
