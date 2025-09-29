"""care resource module."""

from fastapi import APIRouter, status, Request, Depends
from api.v1.app.cart.managers.checkout_manager import CheckoutManager
from api.v1.app.cart.schemas.requests.checkout import CheckoutRequest
from api.v1.app.cart.schemas.responses.checkout import CheckoutResponse
from api.v1.utils.auth2 import oauth2_schema
from api.v1.app.user.models.user_model import User
from api.v1.app.cart.managers.cart_manager import CartManagerRedis
from api.v1.utils.auth2 import get_user_id
from api.v1.app.cart.schemas.requests.cart import CartItem
from uuid import UUID


router = APIRouter(tags=["Cart Endpoints"], prefix="/api/v1/cart")


@router.post("/add", status_code=status.HTTP_200_OK)
async def add_cart_items(request: Request, cart_data: CartItem):
    """
    This will get the user_id if the user is authenticated and if the user is no authenticated, the function will set a
    random user cookie for the anonymous user which expires after 30days.
    :param cart_data:
    :param request:
    :return user_id be it an authenticated user an anonymous user.:
    """
    # get anonymous user from the session id saved as a cookie.
    user_id = get_user_id(request=request)

    return await CartManagerRedis.store_item(user_id=user_id, item=cart_data)


@router.get("", status_code=status.HTTP_200_OK)
async def get_cart(request: Request):
    """ger cart endpoint."""
    user_id = get_user_id(request=request)
    print(f"user_id: {user_id}\n Fetching cart for this user")
    return await CartManagerRedis.get_cart(user_id=user_id)


@router.post("/remove", status_code=status.HTTP_200_OK)
async def remove(request: Request, product_id: UUID):
    """remove cart endpoint."""
    # get anonymous user from the session id saved as a cookie.
    user_id = get_user_id(request=request)
    return await CartManagerRedis.remove_from_cart(
        user_id=user_id, product_id=product_id
    )


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete(request: Request):
    """delete cart endpoint."""
    user_id = get_user_id(request)
    return await CartManagerRedis.clear_cart(user_id=user_id)


@router.post("/checkout", response_model=CheckoutResponse)
async def checkout_cart(payload: CheckoutRequest, user: User = Depends(oauth2_schema)):
    """checkout cart endpoint."""
    return await CheckoutManager.checkout(user.id, payload)
