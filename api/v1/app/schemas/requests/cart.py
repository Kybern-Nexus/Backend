from pydantic import BaseModel


class CartItem(BaseModel):
    user_id: str
    product_id: str
    product_name: str
    store_id: str
    store_name: str
    quantity: int
    price: float

