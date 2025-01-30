from fastapi import APIRouter, status, HTTPException, Request


from ..managers.cart_manager import CartManager
from ...utils.auth2 import get_user_id
from ..schemas.requests.cart import CartItem


router = APIRouter(tags=["Cart Endpoints"], prefix="/cart")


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
    return await CartManager.add_item_to_cart(user_id=user_id, cart_data=cart_data)


@router.get('')
async def get_cart(request: Request):
    user_id = get_user_id(request=request)
    return await CartManager.get_cart_data(user_id=user_id)


@router.delete('/remove')
async def delete_cart(request: Request):
    # get anonymous user from the session id saved as a cookie..
    user_id = get_user_id(request=request)
    return await CartManager.delete_cart(user_id=user_id)

