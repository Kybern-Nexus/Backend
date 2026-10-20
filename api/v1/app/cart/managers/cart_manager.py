"""cart manager."""

from uuid import UUID
from redis import asyncio as aioredis
from fastapi import HTTPException
import json, logging

from api.v1.app.cart.schemas.requests.cart import Cart, CartItem
from api.v1.utils.config import settings
from api.v1.utils.decorators import service_handler

logger = logging.getLogger(__name__)

# Redis setup
response = aioredis.from_url(settings.REDIS_URL, decode_responses=True) if settings.REDIS_URL else aioredis.Redis(
    host=settings.REDIS_HOST,
    port=settings.REDIS_PORT,
    decode_responses=True,
    username="default",
    password=settings.REDIS_PASSWORD or None,
)

CART_EXPIRATION = 86400


async def get_cart_key(user_id: UUID) -> str:
    """get cart key for a user."""
    return f"cart:user:{user_id}"


class CartManagerRedis:
    @staticmethod
    @service_handler("Get user cart")
    async def get_cart(user_id: UUID):
        """get cart for a user."""
        cart_key = await get_cart_key(user_id=user_id)
        cart_data = await response.get(cart_key)

        if cart_data:
            return json.loads(cart_data)
        return {"items": []}

    @staticmethod
    @service_handler("Store cart item")
    async def store_item(user_id: UUID, item: CartItem):
        """store item in cart."""
        cart_key = await get_cart_key(user_id)
        cart_data = await response.get(cart_key)

        cart = Cart(items=[]) if not cart_data else Cart(**json.loads(cart_data))

        for existing_item in cart.items:
            if existing_item.product_id == item.product_id:
                existing_item.quantity += item.quantity
                break
        else:
            cart.items.append(item)

        await response.set(cart_key, cart.json(), ex=CART_EXPIRATION)
        return {"message": "Item added", "cart": cart}

    @staticmethod
    @service_handler("Remove cart item")
    async def remove_from_cart(user_id: UUID, product_id: UUID):
        """remove item from cart.."""
        cart_key = await get_cart_key(user_id)
        cart_data = await response.get(cart_key)

        if not cart_data:
            raise HTTPException(status_code=404, detail="Cart not found")

        cart = Cart(**json.loads(cart_data))
        cart.items = [item for item in cart.items if item.product_id != product_id]

        if cart.items:
            await response.set(cart_key, cart.json(), ex=CART_EXPIRATION)
        else:
            await response.delete(cart_key)

        return {"message": "Item removed", "cart": cart}

    @staticmethod
    @service_handler("Clear user cart")
    async def clear_cart(user_id: UUID):
        """clear user cart."""
        cart_key = await get_cart_key(user_id)
        await response.delete(cart_key)
        return {"message": "Cart cleared"}
