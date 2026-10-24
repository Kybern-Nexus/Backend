"""care resource module."""

from fastapi import APIRouter, status, Depends, HTTPException
from api.v1.app.cart.schemas.requests.checkout import CheckoutRequest
from api.v1.app.cart.schemas.responses.checkout import CheckoutResponse
from api.v1.utils.auth2 import oauth2_schema
from api.v1.app.user.models.user_model import User
from api.v1.app.cart.managers.cart_manager import CartManagerRedis
from api.v1.utils.auth2 import get_cart_user_id
from api.v1.app.cart.schemas.requests.cart import CartItem
from uuid import UUID


router = APIRouter(tags=["Cart Endpoints"], prefix="/api/v1/cart")


@router.post("/add", status_code=status.HTTP_200_OK)
async def add_cart_items(cart_data: CartItem, user_id=Depends(get_cart_user_id)):
    """Add an item to the authenticated user or validated guest cart."""
    return await CartManagerRedis.store_item(user_id=user_id, item=cart_data)


@router.get("", status_code=status.HTTP_200_OK)
async def get_cart(user_id=Depends(get_cart_user_id)):
    """Get the current cart."""
    return await CartManagerRedis.get_cart(user_id=user_id)


@router.post("/remove", status_code=status.HTTP_200_OK)
async def remove(product_id: UUID, user_id=Depends(get_cart_user_id)):
    """remove cart endpoint."""
    # get anonymous user from the session id saved as a cookie.
    return await CartManagerRedis.remove_from_cart(
        user_id=user_id, product_id=product_id
    )


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete(user_id=Depends(get_cart_user_id)):
    """delete cart endpoint."""
    return await CartManagerRedis.clear_cart(user_id=user_id)


@router.post("/checkout", response_model=CheckoutResponse)
async def checkout_cart(payload: CheckoutRequest, user: User = Depends(oauth2_schema)):
    """checkout cart endpoint."""
    raise HTTPException(
        410,
        "Legacy checkout is retired. Cart and agreements do not initiate payment; use the forthcoming verified single-store checkout.",
    )
