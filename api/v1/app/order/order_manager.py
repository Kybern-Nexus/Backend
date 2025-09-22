#!/usr/bin/python3

from fastapi import HTTPException, status
from uuid import UUID, uuid4

from ....supabase.supabase_client import supabase
from api.v1.app.websocket.websocket_manager import WebSocketManager

websocket_manager = WebSocketManager()


class OrderManager:
    @staticmethod
    async def create_order(payload):
        # Convert all UUIDs to strings
        payload["user_id"] = str(payload["user_id"])
        payload["order_id"] = str(uuid4())
        payload["items"] = [
            {**item, "product_id": str(item["product_id"])} for item in payload["items"]
        ]
        # payload["items"] = [str(item["product_id"]) for item in payload["items"]]
        try:
            # Insert the order into Supabase
            response = supabase.table("orders").insert(payload).execute()
            message = {
                "notification": "You have successfully created an order.",
                "order_id": response.data[0]["order_id"],
                "status": response.data[0]["order_status"],
            }
            "to test the user websocket"
            user_id = UUID("fafdb7ce-7fa8-4ccf-be8e-0cfd8b5e537a")

            await websocket_manager.send_notification(user_id=user_id, message=message)

            # items: Dict[str, Any]  # or List[Dict[str, Any]] if it's a list
            return response
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"We are not able to process your order. Something happened here: {ex}",
            )

    @staticmethod
    async def get_filter_order(order_status, user_id, date_range=None):
        try:
            print(order_status)
            query = supabase.table("orders").select("*").eq("user_id", user_id)
            if not query:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="No orders found."
                )
            if order_status:
                query.eq("order_status", str(order_status))
            result = query.execute()

            if not result.data:
                return HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"No {order_status} orders found.",
                )

            if result.data:
                return result
            # else:
            #     raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No result that matches your query.")
        except Exception as ex:
            print(ex)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Something unexpected happened, here: {ex}",
            )

    @staticmethod
    async def get_order_details(order_id, user_id):
        try:
            order = (
                supabase.table("orders")
                .select("*")
                .eq("order_id", order_id)
                .eq("user_id", user_id)
                .single()
                .execute()
            )
            message = {
                "notification": "You have successfully created an order.",
                "order_id": order_id,
                "status": order.data["order_status"],
            }
            await websocket_manager.send_notification(user_id=user_id, message=message)

            return order
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"An error occur here: {ex}",
            )

    @staticmethod
    async def update_order_status(order_status, order_id, user_id):
        # First, check if the order exists and belongs to the user
        result = (
            supabase.table("orders")
            .select("*")
            .eq("user_id", user_id)
            .eq("order_id", order_id)
            .single()
            .execute()
        )

        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such order, we can not change the status.",
            )

        # Update the order
        response = (
            supabase.table("orders")
            .update({"order_status": order_status})
            .eq("order_id", order_id)
            .execute()
        )

        updated_order = response.data[0]  # Because .data is a list of updated rows

        # Send notification
        message = {
            "notification": "Your order status has changed.",
            "order_id": order_id,
            "status": updated_order["order_status"],
        }
        await websocket_manager.send_notification(user_id=user_id, message=message)

        return updated_order

    @staticmethod
    async def list_orders(user_id):
        try:
            orders = (
                supabase.table("orders").select("*").eq("user_id", user_id).execute()
            )
            print(orders)
            return orders
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"An error occur here: {ex}",
            )

    @staticmethod
    async def cancel_order(order_id, user_id, reason):
        try:
            # First, check if the order exists and belongs to the user
            result = (
                supabase.table("orders")
                .select("*")
                .eq("user_id", user_id)
                .eq("order_id", order_id)
                .single()
                .execute()
            )

            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="You don't have such order, we can not cancel the order.",
                )

            # Update the order
            response = (
                supabase.table("orders")
                .update({"is_cancelled": True, "cancellation_reason": reason})
                .eq("order_id", order_id)
                .execute()
            )

            updated_order = response.data[0]  # Because .data is a list of updated rows

            # Send notification
            message = {
                "notification": "Your order has been cancelled successfully.",
                "order_id": order_id,
                "status": updated_order["order_status"],
            }
            await websocket_manager.send_notification(user_id=user_id, message=message)
            print(updated_order)
            return updated_order
        except Exception as ex:
            print(ex)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"This is the issue: {ex}",
            )

    @staticmethod
    async def delete_order(user_id, order_id):
        try:
            result = (
                supabase.table("orders")
                .select("*")
                .eq("user_id", user_id)
                .eq("order_id", order_id)
                .single()
                .execute()
            )
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="You don't have such order, we can not change the status.",
                )

            response = (
                supabase.table("orders")
                .update({"is_deleted": True})
                .eq("order_id", order_id)
                .execute()
            )
            # message = {
            #     "notification": "You have successfully deleted an order.",
            #     "order_id": order_id,
            #     "status": response.data["order_status"]
            # }
            # await websocket_manager.send_notification(user_id=user_id, message=message)

            return response
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"This is the issue: {ex}",
            )

    @staticmethod
    async def delivery_service(response):
        pass
