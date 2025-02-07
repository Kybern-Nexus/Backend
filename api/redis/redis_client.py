# import redis
# import json
# from typing import Dict, List, Optional
# import redis.commands.search.aggregation as aggregations
# import redis.commands.search.reducers as reducers
# from redis.commands.json.path import Path
# from redis.commands.search.field import NumericField, TagField, TextField
# from redis.commands.search.indexDefinition import IndexDefinition, IndexType
# from redis.commands.search.query import Query
#
# # Redis client initialization
# # response = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)
#
# response = redis.Redis(
#     host='redis-19994.c341.af-south-1-1.ec2.redns.redis-cloud.com',
#     port=19994,
#     decode_responses=True,
#     username="default",
#     password="A3a4Hz79EZNIqIJikmcMOB36r0HVO8kG",
# )
#
# schema = (
#     TextField("$.product_id", as_name="product_id"),
#     TextField("$.product_name", as_name="product_name"),
#     TextField("$.user_id", as_name="user_id"),
#     TextField("$.store_id", as_name="store_id"),
#     TextField("$.store_name", as_name="store_name"),
#     NumericField("$.price", as_name="price"),
#     NumericField("$.quantity", as_name="quantity")
# )
#
#
# def create_index():
#     index = response.ft("idx:cart_item")
#     try:
#         # Check if the index already exists by trying to get info
#         index.info()
#         print("Index already exists.")
#     except Exception:
#         # Index does not exist, so create it
#         index.create_index(
#             schema,
#             definition=IndexDefinition(prefix=["cart_item:"], index_type=IndexType.JSON),
#         )
#         print("Index created successfully.")
#
#
# # good = response.ft
#
#
# class RedisOperations:
#
#     @staticmethod
#     async def store_data(user_id: str, data):
#         print(data)
#         key = f"cart_item:{user_id}:{data['product_id']}"  # Unique key for each item
#
#         # Store the data as JSON
#         response.json().set(key, Path.root_path(), data)
#         print(key)
#
#         return {"message": "Cart item stored successfully", "key": key}
#
#     @staticmethod
#     async def retrieve(user_id: str):
#         pass
#
#     @staticmethod
#     async def update_cart_item(user_id: str, product_id: str, updated_data: dict):
#         pass
#
#     @staticmethod
#     async def remove_cart_item(user_id: str, product_id: str):
#         pass
#
#     @staticmethod
#     async def delete_cart(user_id: str):
#         pass

# class RedisOperations:
#     CART_FIELD = "cart_items"  # Field name for storing cart items in hash
#     NOT_FOUND = "You do not have anything in your cart."
#
#     @staticmethod
#     async def store_data(user_id: str, data: dict):
#         """
#         Store cart data for a user. If a cart exists, append new items.
#         """
#         # Get existing cart data
#         current_data = await RedisOperations.retrieve(user_id=user_id)
#
#         # Ensure existing cart is a proper list
#         if RedisOperations.CART_FIELD in current_data:
#             try:
#                 current_items = current_data[RedisOperations.CART_FIELD]
#
#                 # If stored as a JSON string, deserialize it
#                 if isinstance(current_items, str):
#                     current_items = json.loads(current_items)
#
#                 # Ensure it's a list
#                 if not isinstance(current_items, list):
#                     current_items = [current_items]
#             except json.JSONDecodeError:
#                 current_items = []
#         else:
#             current_items = []
#
#         # Append new item
#         current_items.append(data)
#
#         # Store updated cart (ensure it is JSON serialized)
#         response.hset(
#             name=user_id,
#             mapping={RedisOperations.CART_FIELD: json.dumps(current_items)}
#         )
#
#         return current_items
#
#     @staticmethod
#     async def retrieve(user_id: str) -> dict:
#         """
#         Retrieve cart data for a user.
#         Returns the hash with cart items parsed from JSON.
#         """
#         result = response.hgetall(name=user_id)
#
#         # Parse cart items if they exist
#         if RedisOperations.CART_FIELD in result:
#             try:
#                 result[RedisOperations.CART_FIELD] = json.loads(result[RedisOperations.CART_FIELD])
#             except json.JSONDecodeError:
#                 result[RedisOperations.CART_FIELD] = []
#
#         return result
#
#     @staticmethod
#     async def update_cart_item(user_id: str, product_id: str, updated_data: dict):
#         """
#         Update a specific item in the cart.
#         """
#         current_data = await RedisOperations.retrieve(user_id=user_id)
#
#         if RedisOperations.CART_FIELD not in current_data:
#             return RedisOperations.NOT_FOUND
#
#         try:
#             cart_items = current_data[RedisOperations.CART_FIELD]
#             if not isinstance(cart_items, list):
#                 cart_items = [cart_items]
#
#             # Find the item with matching product_id and update it
#             for item in cart_items:
#                 if item.get('product_id') == product_id:
#                     item.update(updated_data)
#
#                     # Store updated cart
#                     await response.hset(
#                         name=user_id,
#                         mapping={RedisOperations.CART_FIELD: json.dumps(cart_items)}
#                     )
#                     return cart_items
#
#             # If we get here, no matching product was found
#             return RedisOperations.NOT_FOUND
#
#         except json.JSONDecodeError:
#             return RedisOperations.NOT_FOUND
#
#     @staticmethod
#     async def remove_cart_item(user_id: str, product_id: str):
#         """
#         Remove a specific item from the cart.
#         """
#         current_data = await RedisOperations.retrieve(user_id=user_id)
#
#         if RedisOperations.CART_FIELD not in current_data:
#             return RedisOperations.NOT_FOUND
#
#         try:
#             cart_items = current_data[RedisOperations.CART_FIELD]
#             if not isinstance(cart_items, list):
#                 cart_items = [cart_items]
#
#             # Find the index of the item with matching product_id
#             for index, item in enumerate(cart_items):
#                 if item.get('product_id') == product_id:
#                     # Remove the item
#                     cart_items.pop(index)
#
#                     # Store updated cart or delete if empty
#                     if cart_items:
#                         await response.hset(
#                             name=user_id,
#                             mapping={RedisOperations.CART_FIELD: json.dumps(cart_items)}
#                         )
#                     else:
#                         await RedisOperations.delete_cart(user_id)
#
#                     return cart_items
#
#             # If no matching product was found
#             return RedisOperations.NOT_FOUND
#
#         except json.JSONDecodeError:
#             return RedisOperations.NOT_FOUND
#
#     @staticmethod
#     async def delete_cart(user_id: str):
#         """
#         Delete the entire cart for a user.
#         """
#         return response.delete(user_id)
#
