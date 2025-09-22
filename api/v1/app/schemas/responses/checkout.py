from pydantic import BaseModel, UUID4


class CheckoutResponse(BaseModel):
    order_id: UUID4
    amount: float
    payment_url: str
    reference: str
