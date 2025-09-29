"""notification manager module."""

# managers/notification_manager.py
from api.supabase.supabase_client import supabase
from api.v1.utils.decorators import service_handler
from api.v1.utils.email_sender import send_email
from fastapi import HTTPException
from datetime import datetime
import uuid, logging

logger = logging.getLogger(__name__)


class NotificationManager:
    """notification manager class."""

    @staticmethod
    @service_handler("Create Notification")
    async def create_notification(data: dict):
        """create notifications."""
        notification = {
            "id": str(uuid.uuid4()),
            "user_id": str(data["user_id"]),
            "title": data["title"],
            "body": data["body"],
            "type": data.get("type", "negotiation"),
            "read": False,
            "created_at": datetime.now().isoformat(),
        }
        supabase.table("notifications").insert(notification).execute()
        return {"message": "Notification created successfully."}

    @staticmethod
    @service_handler("Get User Notifications")
    async def get_user_notifications(user_id: str, unread_only: bool = False):
        """get user notification."""
        query = (
            supabase.table("notifications")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
        )
        if unread_only:
            query = query.eq("read", False)
        result = query.execute()
        if not result.data:
            return {"message": "No unread notifications found."}
        return {
            "message": "Notification retrived successfully.",
            "notifications": result.data,
        }

    @staticmethod
    @service_handler("Send Email Notification")
    async def send_email_notification(user_id: str, subject: str, body: str) -> dict:
        """send email notification."""
        # Fetch user email from Supabase
        user_resp = (
            supabase.table("users").select("email").eq("id", user_id).single().execute()
        )
        if not user_resp.data:
            return {}
        email = user_resp.data["email"]
        if not email:
            return {}
        # Send email
        await send_email(to_email=email, subject=subject, body=body)
        return {"message": "Email notification sent successfully."}

    @staticmethod
    @service_handler("Mark Notification as Read")
    async def mark_notification_as_read(notification_id: str, user_id: str) -> dict:
        """mark notification as read."""
        # Check if the notification exists and belongs to the user
        notify = (
            supabase.table("notifications")
            .select("*")
            .eq("id", notification_id)
            .single()
            .execute()
        )
        if not notify.data or notify.data["user_id"] != user_id:
            raise HTTPException(
                status_code=403,
                detail="Notification not found or does not belong to the user.",
            )

        # Update the notification status to read
        result = (
            supabase.table("notifications")
            .update({"read": True})
            .eq("id", notification_id)
            .execute()
        )

        return {
            "message": "Notification marked as read successfully.",
            "data": result.data,
        }

    @staticmethod
    @service_handler("Mark All Notifications as Read")
    async def mark_all_notifications_as_read(user_id: str) -> dict:
        """mark all notifications as read."""
        # Update all notifications for the user to read
        result = (
            supabase.table("notifications")
            .update({"read": True})
            .eq("user_id", user_id)
            .execute()
        )
        return {
            "message": "All notifications marked as read successfully.",
            "data": result.data,
        }

    @staticmethod
    @service_handler("Delete Notification")
    async def delete_notification(notification_id: str, user_id: str) -> dict:
        """delete notification."""
        # Check if the notification exists and belongs to the user
        notify = (
            supabase.table("notifications")
            .select("*")
            .eq("id", notification_id)
            .single()
            .execute()
        )
        if not notify.data or notify.data["user_id"] != user_id:
            raise HTTPException(
                status_code=403,
                detail="Notification not found or does not belong to the user.",
            )

        # Delete the notification
        result = (
            supabase.table("notifications").delete().eq("id", notification_id).execute()
        )
        return {"message": "Notification deleted successfully."}

    @staticmethod
    @service_handler("Delete All Notifications")
    async def delete_all_notifications(user_id: str) -> dict:
        """delete all notifications."""
        # Delete all notifications for the user
        result = (
            supabase.table("notifications").delete().eq("user_id", user_id).execute()
        )
        return {"message": "All notifications deleted successfully."}
