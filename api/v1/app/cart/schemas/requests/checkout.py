from pydantic import BaseModel, UUID4, EmailStr
from typing import List, Dict


class CheckoutRequest(BaseModel):
    email: EmailStr
    delivery_address: str
    total_amount: float
    items: List[Dict[str, str | int]]
