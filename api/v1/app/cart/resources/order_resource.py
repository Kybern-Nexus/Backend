"""order router module."""
#!/usr/bin/python3

from uuid import UUID
from fastapi import APIRouter, Depends, Request, status, WebSocket, WebSocketDisconnect
from api.v1.app.cart.managers.order_manager import OrderManager, websocket_manager
from api.v1.utils.auth2 import oauth2_schema, is_admin_or_merchant
from api.v1.app.user.models.user_model import User
from api.v1.app.cart.schemas.requests.order import OrderCreate, CancelOrderRequest
from api.v1.app.payment.managers.payment_manager import PaymentManager
from api.v1.app.enums.enums import OrderStatus

router = APIRouter(prefix="/api/v1/orders", tags=["Orders Resource"])


@router.post("/create", status_code=status.HTTP_201_CREATED)
async def create_order(order: OrderCreate, user=Depends(oauth2_schema)):
    """This sends the order data sent from the frontend to the OrderManager for processing and validations."""
    # Assign the authenticated user's ID if not provided in the request
    order_dict = order.model_dump()
    order_dict["user_id"] = user.id
    return await OrderManager.create_order(order_dict)


# Get Order
@router.get("", status_code=status.HTTP_200_OK)
async def get_order_with_filter(
    order_status: OrderStatus, user: User = Depends(oauth2_schema)
):
    """Retrieve an order by its ID."""
    # to be concluded later as per the filtering based on date.
    return await OrderManager.get_filter_order(
        user_id=user.id, order_status=order_status.name
    )


# List Orders
@router.get("/all", status_code=status.HTTP_200_OK)
async def list_orders(user: User = Depends(oauth2_schema)):
    """List all orders."""
    return await OrderManager.list_orders(user_id=user.id)


# Append Items to Order
@router.get("/{order_id}", status_code=status.HTTP_200_OK)
async def get_order_details(order_id, user: User = Depends(oauth2_schema)):
    """Append items to the order's items list and recalculate total price."""
    # res = await OrderManager.get_order_details(order_id=order_id, user_id=user.id)
    return await OrderManager.get_order_details(order_id=order_id, user_id=user.id)


# Update Specific Item in Order
@router.put("/{order_id}/status", status_code=status.HTTP_200_OK)
async def update_order_status(
    request: Request,
    order_id,
    user_id,
    status: OrderStatus,
    user=Depends(oauth2_schema),
):
    """Update a specific item in the order's items list and recalculate total price."""
    is_admin_or_merchant(request)
    # is_admin(user)
    return await OrderManager.update_order_status(
        order_id=order_id, user_id=user_id, order_status=status.name
    )


# Remove Specific Item from Order
# @router.patch("/{order_id}/remove")
# async def remove_order_item(order_id, item_name):
#     """Remove a specific item from the order's items list and recalculate total price."""
#     return await OrderManager.remove_order_item(order_id, item_name)


# Cancel Order
@router.put("/{order_id}/cancel", status_code=status.HTTP_200_OK)
async def cancel_order(
    order_id: UUID, reason: CancelOrderRequest, user: User = Depends(oauth2_schema)
):
    """Cancel an order by updating its status."""
    res = await OrderManager.cancel_order(
        order_id=order_id, user_id=user.id, reason=reason.model_dump()
    )
    print(res)
    return res
    # return await OrderManager.cancel_order(order_id=order_id, user_id=user.id, reason=reason)


# Delete Order
@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(order_id: UUID, user: User = Depends(oauth2_schema)):
    """Delete an order by its ID."""
    return await OrderManager.delete_order(order_id=str(order_id), user_id=user.id)


@router.post("/{order_id}/release", status_code=status.HTTP_200_OK)
async def confirm_delivery_and_release_payment(
    order_id: UUID, user: User = Depends(oauth2_schema)
):
    """Buyer confirms delivery — releases payment to seller's wallet."""
    return await PaymentManager.release_payment(order_id=order_id, buyer_id=user.id)


@router.websocket("/notification/{user_id}")
async def notification_endpoint(websocket: WebSocket, user_id: UUID):
    """Websocket connection for real-time order updates"""
    import asyncio
    if not await websocket_manager.connect(user_id=user_id, websocket=websocket):
        return
    try:
        while await websocket_manager.valid(user_id,websocket):
            try:
                await asyncio.wait_for(websocket.receive_text(),timeout=2)
            except asyncio.TimeoutError:
                pass
    except WebSocketDisconnect:
        pass
    finally:
        await websocket_manager.disconnect(user_id,websocket)
