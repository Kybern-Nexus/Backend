from fastapi import HTTPException, status

from ....redis.redis_client import RedisOperations


class CartManager:

    @staticmethod
    async def add_item_to_cart(user_id: str, cart_data):
        """
        This function stores the cart item the user does not have a cart already and adds to the cart data if
        there was a cart for the user before.
        :param user_id:
        :param cart_data:
        :return new cart data:
        """
        if not user_id:
            return HTTPException(detail="Please, provide a user_id", status_code=status.HTTP_201_CREATED)
        return await RedisOperations.store_data(user_id=user_id, data=cart_data.model_dump())

    @staticmethod
    async def get_cart_data(user_id):
        if not user_id:
            return HTTPException(detail="You do not have any item in your cart.", status_code=status.HTTP_404_NOT_FOUND)
        return await RedisOperations.retrieve(user_id=user_id)

    @staticmethod
    async def delete_cart(user_id: str):
        if not user_id:
            return HTTPException(detail="You do not have any active cart.", status_code=status.HTTP_404_NOT_FOUND)
        return await RedisOperations.delete_cart(user_id=user_id)

