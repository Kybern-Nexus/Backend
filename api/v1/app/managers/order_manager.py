#!/usr/bin/python3

from fastapi import HTTPException, status

from ..models.order_model import Order
from ..schemas.requests.order import OrderCreate
from ..models.enums import OrderStatus
from ....supabase.supabase_client import supabase
from ..managers.websocket_manager import WebSocketManager

websocket_manager = WebSocketManager()


class OrderManager:

    @staticmethod
    async def create_order(payload):
        # Extract product IDs from the items list
        product_ids = [item["product_id"] for item in payload["items"]]

        # Update payload to include only product IDs in the items field
        payload["items"] = product_ids

        # Check if the user has already placed an order
        result = supabase.table("orders").select("*").eq("user_id", payload["user_id"]).execute()

        if result.data:
            raise HTTPException(detail="You have already placed an order for this specific order.",
                                status_code=status.HTTP_403_FORBIDDEN)

        try:
            # Insert the order into Supabase
            response = supabase.table("orders").insert(payload).execute()
            return response
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail=f"We are not able to process your order. Something happened here: {ex}")
    @staticmethod
    async def get_filter_order(order_status, user_id, date_range = None):
        try:
            query = supabase.table("orders").select("*").eq("user_id", user_id)
            if not query:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No orders found.")
            if order_status:
                query.eq("order_status", order_status)
            result = query.execute()

            if result.data:
                return result
            else:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No result that matches your query.")
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail=f"Something unexpected happened, here: {ex}")

    @staticmethod
    async def get_order_details(order_id, user_id):
        try:
            order = supabase.table("orders").select("*").eq("order_id", order_id).eq("user_id", user_id).execute()
            message = {
                "notification": "You have successfully created an order.",
                "order_id": order_id,
                "status": order["data"]["order_status"]
            }
            await websocket_manager.send_notification(user_id=user_id, message=message)

            return order
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"An error occur here: {ex}")

    @staticmethod
    async def update_order_status(order_status, order_id, user_id):
        result = (supabase.table("orders").select("*").eq("owner_id", user_id)
                  .eq("order_id", order_id).single().execute())
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such order, we can not change the status."
            )

        response = supabase.table("orders").update(order_status).eq("order_id", order_id).execute()
        message = {
            "notification": "Your order status has changed.",
            "order_id": order_id,
            "status": response["data"]["order_status"]
        }
        await websocket_manager.send_notification(user_id=user_id, message=message)

        return response

    @staticmethod
    async def list_orders(user_id):
        try:
            orders = supabase.table("orders").select("*").eq("user_id", user_id).execute()
            if not orders.count:
                print(orders)
                orders = []
                return orders
            return orders
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail=f"An error occur here: {ex}")

    @staticmethod
    async def cancel_order(order_id, user_id):
        try:
            result = (supabase.table("orders").select("*").eq("user_id", user_id)
                      .eq("order_id", order_id).single().execute())
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="You don't have such order, we can not change the status."
                )

            response = supabase.table("orders").update({'is_cancel': True}).eq("order_id", order_id).execute()
            message = {
                "notification": "Your order status has changed.",
                "order_id": order_id,
                "status": response["data"]["order_status"]
            }
            await websocket_manager.send_notification(user_id=user_id, message=message)

            return response
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"This is the issue: {ex}")

    @staticmethod
    async def delete_order(user_id, order_id):
        try:
            result = (supabase.table("orders").select("*").eq("user_id", user_id)
                      .eq("order_id", order_id).single().execute())
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="You don't have such order, we can not change the status."
                )

            response = supabase.table("orders").update({'is_deleted': True}).eq("order_id", order_id).execute()
            message = {
                "notification": "You have successfully deleted an order.",
                "order_id": order_id,
                "status": response["data"]["order_status"]
            }
            await websocket_manager.send_notification(user_id=user_id, message=message)

            return response
        except Exception as ex:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                detail=f"This is the issue: {ex}")

    @staticmethod
    async def delivery_service(response):

        pass

