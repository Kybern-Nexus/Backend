from dataclasses import dataclass


@dataclass
class CartItemClass:
    """cart item data structure class."""

    user_id: str
    product_id: str
    product_name: str
    store_id: str
    store_name: str
    seller_id: str
    quantity: int = 0
    price: float = 0.0
