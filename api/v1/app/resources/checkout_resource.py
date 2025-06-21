from fastapi import APIRouter, Depends
from ...utils.auth2 import oauth2_schema
from ..models.user_model import User
from ..managers.checkout_manager import CheckoutManager
from ..schemas.requests.checkout import CheckoutRequest
from ..schemas.responses.checkout import CheckoutResponse

router = APIRouter(prefix="/api/v1/cart", tags=["Checkout"])

@router.post("/checkout", response_model=CheckoutResponse)
async def checkout_cart(payload: CheckoutRequest, user: User = Depends(oauth2_schema)):
    return await CheckoutManager.checkout(user.id, payload)
