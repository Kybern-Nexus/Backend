"""checkout resource."""

from fastapi import APIRouter, Depends
from api.v1.utils.auth2 import oauth2_schema
from api.v1.app.user.models.user_model import User
from api.v1.app.cart.managers.checkout_manager import CheckoutManager
from api.v1.app.cart.schemas.requests.checkout import CheckoutRequest
from api.v1.app.cart.schemas.responses.checkout import CheckoutResponse

router = APIRouter(prefix="/api/v1/cart", tags=["Checkout"])


@router.post("/checkout", response_model=CheckoutResponse)
async def checkout_cart(payload: CheckoutRequest, user: User = Depends(oauth2_schema)):
    """checkout cart."""
    return await CheckoutManager.checkout(user.id, payload)
