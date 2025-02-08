#!/usr/bin/python3

from uuid import UUID
from fastapi import APIRouter, Depends, Request, status, WebSocket, WebSocketDisconnect
from typing import List
from ..schemas.requests.order import OrderRead
from ..managers.order_manager import OrderManager
from ...utils.auth2 import oauth2_schema, is_merchant, is_admin
from ..models.user_model import User
from ..schemas.requests.order import OrderCreate
from ..managers.websocket_manager import WebSocketManager

websocket_manager = WebSocketManager()
router = APIRouter(prefix="/api/orders", tags=["Orders Resource"])


@router.post("/create", status_code=status.HTTP_201_CREATED)
async def create_order(order: OrderCreate, user=Depends(oauth2_schema)):
    """
    This sends the order data sent from the frontend to the OrderManager for processing and validations.
    """
    # Set the user ID from the authentication header if not provided
    order.user_id = user.id

    # Convert Pydantic model to dictionary and process items
    order_data = order.model_dump()

    # Pass the processed data to the OrderManager
    return await OrderManager.create_order(order_data)

# Get Order
@router.get("", response_model=OrderRead, status_code=status.HTTP_200_OK)
async def get_order_with_filter(order_status, user: User = Depends(oauth2_schema)):
    """Retrieve an order by its ID."""
    # to be concluded later as per the filtering based on date.
    return await OrderManager.get_filter_order(user_id=user.id, order_status=order_status)


# List Orders
@router.get("/all", response_model=List[OrderRead], status_code=status.HTTP_200_OK)
async def list_orders(user: User = Depends(oauth2_schema)):
    """List all orders."""
    return await OrderManager.list_orders(user_id=user.id)


# Append Items to Order
@router.get("/{order_id}", status_code=status.HTTP_200_OK)
async def get_order_details(order_id, user: User = Depends(oauth2_schema)):
    """Append items to the order's items list and recalculate total price."""
    return await OrderManager.get_order_details(order_id=order_id, user_id=user.id)


# Update Specific Item in Order
@router.put("/{order_id}/status", status_code=status.HTTP_201_CREATED)
async def update_order_status(request: Request, order_id, user_id, status):
    """Update a specific item in the order's items list and recalculate total price."""
    is_merchant(request)
    is_admin(request)
    return await OrderManager.update_order_status(order_id=order_id, user_id=user_id, order_status=status)


# Remove Specific Item from Order
# @router.patch("/{order_id}/remove")
# async def remove_order_item(order_id, item_name):
#     """Remove a specific item from the order's items list and recalculate total price."""
#     return await OrderManager.remove_order_item(order_id, item_name)


# Cancel Order
@router.put("/{order_id}/cancel", status_code=status.HTTP_200_OK)
async def cancel_order(order_id: UUID, user: User = Depends(oauth2_schema)):
    """Cancel an order by updating its status."""

    return await OrderManager.cancel_order(order_id=order_id, user_id=user.id)


# Delete Order
@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(order_id: UUID, user: User = Depends(oauth2_schema)):
    """Delete an order by its ID."""

    return await OrderManager.delete_order(order_id=order_id, user_id=user.id)


@router.websocket("/notification/{user_id}")
async def notification_endpoint(websocket: WebSocket, user_id: UUID):
    """Websocket connection for real-time order updates"""
    await websocket_manager.connect(user_id=user_id, websocket=websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await websocket_manager.disconnect(user_id=user_id)