"""Order persistence in the application database."""
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from functools import partial

from api.v1.app.cart.models.order_model import Order
from api.v1.app.store.models.product_model import Product
from api.v1.app.enums.enums import OrderStatus, PaymentStatus
from api.v1.database.transactions import transactional, identifier, record, after_commit
from api.v1.utils.decorators import service_handler
from api.v1.app.websocket.websocket_manager import WebSocketManager

websocket_manager = WebSocketManager()


def notify_order(db, order, message):
    after_commit(db, partial(
        websocket_manager.send_notification, user_id=order.user_id,
        message={"notification": message, "order_id": str(order.order_id), "status": order.order_status.value},
    ))


def owned_order(db, order_id, user_id, lock=False):
    query = db.query(Order).filter(
        Order.order_id == identifier(order_id), Order.user_id == identifier(user_id),
        Order.is_deleted.is_(False),
    )
    order = (query.with_for_update() if lock else query).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


class OrderManager:
    @staticmethod
    @service_handler("Create order")
    @transactional
    async def create_order(payload, *, db=None):
        data = jsonable_encoder(payload)
        items = data.get("items", [])
        if not items:
            raise HTTPException(status_code=400, detail="An order must contain items.")
        # Derive seller identity from the catalog, never from client-supplied items.
        sellers = set()
        for item in items:
            product = db.get(Product, identifier(item.get("product_id")))
            if product is None or product.deleted_at is not None:
                raise HTTPException(status_code=404, detail="Product not found.")
            sellers.add(product.owner_id)
            item["seller_id"] = str(product.owner_id)
        if len(sellers) != 1:
            raise HTTPException(status_code=400, detail="Create a separate order for each seller.")
        order = Order(
            user_id=identifier(data["user_id"]), seller_id=sellers.pop(),
            total_amount=data["total_amount"], delivery_address=data["delivery_address"],
            items=items, payment_details=data.get("payment_details", {}),
            payment_status=PaymentStatus.pending, order_status=OrderStatus.pending,
        )
        db.add(order)
        db.flush()
        notify_order(db, order, "You have successfully created an order.")
        return {"data": [record(order)]}

    @staticmethod
    @service_handler("Get orders")
    @transactional
    async def get_filter_order(order_status, user_id, date_range=None, *, db=None):
        query = db.query(Order).filter(Order.user_id == identifier(user_id), Order.is_deleted.is_(False))
        if order_status:
            query = query.filter(Order.order_status == OrderStatus(order_status))
        if date_range:
            start, end = date_range
            query = query.filter(Order.created_at.between(start, end))
        return {"data": [record(order) for order in query.order_by(Order.created_at.desc()).all()]}

    @staticmethod
    @service_handler("Get order")
    @transactional
    async def get_order_details(order_id, user_id, *, db=None):
        return {"data": record(owned_order(db, order_id, user_id))}

    @staticmethod
    @service_handler("Update order")
    @transactional
    async def update_order_status(order_status, order_id, user_id, *, db=None):
        order = owned_order(db, order_id, user_id, lock=True)
        order.order_status = OrderStatus(order_status)
        db.flush()
        notify_order(db, order, "Your order status has changed.")
        return record(order)

    @staticmethod
    async def list_orders(user_id, *, db=None):
        return await OrderManager.get_filter_order(None, user_id, db=db)

    @staticmethod
    @service_handler("Cancel order")
    @transactional
    async def cancel_order(order_id, user_id, reason, *, db=None):
        order = owned_order(db, order_id, user_id, lock=True)
        order.is_cancelled = True
        order.order_status = OrderStatus.cancelled
        order.cancellation_reason = jsonable_encoder(reason)
        db.flush()
        notify_order(db, order, "Your order has been cancelled successfully.")
        return record(order)

    @staticmethod
    @service_handler("Delete order")
    @transactional
    async def delete_order(user_id, order_id, *, db=None):
        order = owned_order(db, order_id, user_id, lock=True)
        order.is_deleted = True
        db.flush()
        return {"data": [record(order)]}
