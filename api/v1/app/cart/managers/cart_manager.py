"""PostgreSQL-owned carts; Redis remains only an ephemeral service."""
from uuid import UUID
from fastapi import HTTPException
from api.infrastructure.clients import create_redis_client
from api.v1.utils.config import settings
from api.v1.database import db as database
from api.infrastructure.identity.guests import cart_row
from api.infrastructure.identity.models import IdentityCart

# Compatibility reference for rate-limiter startup; not cart storage.
response = create_redis_client(settings)


class CartManagerRedis:
    @staticmethod
    async def get_cart(user_id: UUID):
        with database.SessionLocal() as db:
            row = db.get(IdentityCart, user_id)
            return {"items": row.items if row else []}

    @staticmethod
    async def store_item(user_id: UUID, item):
        if item.quantity <= 0:
            raise HTTPException(400, "Quantity must be positive")
        with database.SessionLocal.begin() as db:
            row = cart_row(db, user_id)
            items = list(row.items)
            value = item.model_dump(mode="json")
            value['user_id'] = str(user_id)
            found = next((x for x in items if x['product_id'] == value['product_id'] and x['store_id'] == value['store_id']), None)
            if found:
                found['quantity'] += value['quantity']
            else:
                items.append(value)
            row.items = items
            return {"message": "Item added", "cart": {"items": items}}

    @staticmethod
    async def remove_from_cart(user_id: UUID, product_id: UUID):
        with database.SessionLocal.begin() as db:
            row = cart_row(db, user_id)
            row.items = [x for x in row.items if x['product_id'] != str(product_id)]
            return {"message": "Item removed", "cart": {"items": row.items}}

    @staticmethod
    async def clear_cart(user_id: UUID):
        with database.SessionLocal.begin() as db:
            cart_row(db, user_id).items = []
        return {"message": "Cart cleared"}
