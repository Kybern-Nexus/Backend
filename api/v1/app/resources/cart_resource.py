from fastapi import APIRouter, status, Request


from ..managers.cart_manager import CartManagerRedis
from ...utils.auth2 import get_user_id
from ..schemas.requests.cart import CartItem

# I am thinking of writing a separate route for an authenticated users, we will discuss this later.
router = APIRouter(tags=["Cart Endpoints"], prefix="/cart")


@router.post("/items/", status_code=status.HTTP_200_OK)
async def add_cart_items(request: Request, cart_data: CartItem):
    """
    This will get the user_id if the user is authenticated and if the user is no authenticated, the function will set a
    random user cookie for the anonymous user which expires after 30days.
    :param cart_data:
    :param request:
    :return user_id be it an authenticated user an anonymous user.:
    """
    # get anonymous user from the session id saved as a cookie.
    # user_id = get_user_id(request=request)

    return await CartManagerRedis.store_item(cart_item=cart_data, request=request)


@router.get('/items/', status_code=status.HTTP_200_OK)
async def get_cart(request: Request):
    cart_id = request.cookies.get("cart_id")
    print(f"Cart ID: {cart_id}\nFetching cart for this user")
    return await CartManagerRedis.get_cart(cart_id=cart_id)


@router.delete('/items/{product_id}', status_code=status.HTTP_200_OK)
async def remove(request: Request, product_id: str):
    # get anonymous user from the session id saved as a cookie.
    user_id = get_user_id(request=request)
    return await CartManagerRedis.remove_from_cart(user_id=user_id, product_id=product_id)


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete(request: Request):
    user_id = get_user_id(request)
    return await CartManagerRedis.clear_cart(user_id=user_id)


