import json
from uuid import UUID, uuid4
from redis import asyncio as aioredis
from fastapi import HTTPException, Request, Response


from ..schemas.requests.cart import Cart


response = aioredis.Redis(
    host='redis-17201.c81.us-east-1-2.ec2.redns.redis-cloud.com',
    port=17201,
    decode_responses=True,
    username="default",
    password="OYNQOkpB79cklZoZt6a4eBnCvAX452zj"
)


CART_EXPIRATION = 86400


async def get_cart_key(user_id: UUID) -> str:
    return f"cart:user:{user_id}"


class CartManagerRedis:

    @staticmethod
    async def get_cart(cart_id):
        if not cart_id:
            raise HTTPException(status_code=404, detail="No cart ID found in cookies")

        # Construct the Redis key as done in store_item
        redis_key = f"cart:{cart_id}"

        # Get all items in the cart using HGETALL since we're dealing with a hash
        cart_data = await response.hgetall(redis_key)

        if not cart_data:
            return {"message": "Cart is empty"}

        # Format the cart data for better readability
        formatted_items = {}
        for field, quantity in cart_data.items():
            # Extract product_id from the field (product:{product_id})
            product_id = field.split(':')[1] if ':' in field else field
            formatted_items[product_id] = int(quantity)

        return {"cart_id": cart_id, "items": formatted_items}
    @staticmethod
    async def store_item(request: Request, cart_item):
        cart_id = request.cookies.get("cart_id")
        print(cart_id)
        resp = Response()
        if not cart_id:
            cart_id = str(uuid4())
            resp.set_cookie(key="cart_id", value=cart_id, max_age=2592000, httponly=True, samesite="lax")  # 30 days
            print(f"Setting cookie: cart_id={cart_id}")
        redis_key = f"cart:{cart_id}"
        print(redis_key)
        await response.hincrby(redis_key, f"product:{cart_item.product_id}", cart_item.quantity)
        await response.expire(redis_key, 60 * 60 * 24 * 30)  # Reset TTL
        return {"message": "Item added to cart", "items": cart_item}

        # cart_key = await get_cart_key(user_id)
        # cart_data = await response.get(cart_key)
        #
        # cart = Cart(items=[]) if not cart_data else Cart(**json.loads(cart_data))
        #
        # # Check if item exists, update quantity if so
        # for existing_item in cart.items:
        #     if existing_item.product_id == item.product_id:
        #         existing_item.quantity += item.quantity
        #         break
        # else:
        #     cart.items.append(item)  # Add new item
        #
        # await response.set(cart_key, cart.json(), ex=CART_EXPIRATION)
        # return {"message": "Item added", "cart": cart}

    @staticmethod
    async def remove_from_cart(user_id: UUID, product_id: UUID):
        """ Remove an item from the cart """
        cart_key = await get_cart_key(user_id)
        cart_data = await response.get(cart_key)

        if not cart_data:
            raise HTTPException(status_code=404, detail="Cart not found")

        cart = Cart(**json.loads(cart_data))
        cart.items = [item for item in cart.items if item.product_id != product_id]

        if cart.items:
            await response.set(cart_key, cart.json(), ex=CART_EXPIRATION)
        else:
            await response.delete(cart_key)  # Delete if empty

        return {"message": "Item removed", "cart": cart}

    @staticmethod
    async def clear_cart(user_id: UUID):
        """ Clear the user's cart """
        cart_key = await get_cart_key(user_id)
        await response.delete(cart_key)
        return {"message": "Cart cleared"}


# from ....redis.redis_client import RedisOperations
# # from ..models.cart_dataclass import CartItem
#
#
# class CartManager:
#
#     @staticmethod
#     async def save_data(user_id: str, cart_item_data):
#
#         return RedisOperations.store_data(user_id=user_id, data=cart_item_data)

# class CartManager:
#
#     @staticmethod
#     async def add_item_to_cart(user_id: str, cart_data):
#         """
#         Adds an item to the cart. If a cart exists, appends to it instead of overwriting.
#         """
#         if not user_id:
#             raise HTTPException(
#                 detail="Please, provide a user_id",
#                 status_code=status.HTTP_400_BAD_REQUEST
#             )
#
#         # Retrieve existing cart data
#         existing_cart = await RedisOperations.retrieve(user_id=user_id)
#
#         # Ensure we correctly extract cart items
#         if existing_cart and RedisOperations.CART_FIELD in existing_cart:
#             cart_items = existing_cart[RedisOperations.CART_FIELD]  # Retrieve the stored cart items
#
#             if isinstance(cart_items, str):  # If it's stored as a JSON string, deserialize it
#                 try:
#                     cart_items = json.loads(cart_items)
#                 except json.JSONDecodeError:
#                     cart_items = []  # If corrupted, start fresh
#             elif not isinstance(cart_items, list):  # Ensure it's always a list
#                 cart_items = [cart_items]
#         else:
#             cart_items = []
#
#         # Append new item and store updated cart
#         cart_items.append(cart_data.model_dump())
#
#         await RedisOperations.store_data(user_id=user_id, data=cart_items)  # No need for json.dumps here
#
#         return cart_items  # Return the updated cart
#
#     @staticmethod
#     async def get_cart_data(user_id):
#         """Retrieve a user's cart items."""
#         if not user_id:
#             raise HTTPException(
#                 detail="You do not have any item in your cart.",
#                 status_code=status.HTTP_404_NOT_FOUND
#             )
#
#         cart_data = await RedisOperations.retrieve(user_id=user_id)
#
#         if cart_data:
#             try:
#                 return json.dumps(cart_data)  # Convert from string to list of dicts
#             except json.JSONDecodeError:
#                 return []  # If corruption happens, return an empty list
#
#         return []
#
#     @staticmethod
#     async def delete_cart(user_id: str):
#         """Delete a user's cart."""
#         if not user_id:
#             raise HTTPException(
#                 detail="You do not have any active cart.",
#                 status_code=status.HTTP_404_NOT_FOUND
#             )
#
#         return await RedisOperations.delete_cart(user_id=user_id)
