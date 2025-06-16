# managers/notification_manager.py
from ....supabase.supabase_client import supabase
from ...utils.decorators import service_handler
from ...utils.email_sender import send_email
from fastapi import HTTPException
from datetime import datetime
import uuid

class NotificationManager:

    @staticmethod
    @service_handler("Create Notification")
    async def create_notification(data: dict):
        notification = {
            "id": str(uuid.uuid4()),
            "user_id": str(data["user_id"]),
            "title": data["title"],
            "body": data["body"],
            "type": data.get("type", "negotiation"),
            "read": False,
            "created_at": datetime.now().isoformat()
        }
        supabase.table("notifications").insert(notification).execute()
        return {"message": "Notification created successfully."}

    @staticmethod
    @service_handler("Get User Notifications")
    async def get_user_notifications(user_id: str, unread_only: bool = False):
        query = supabase.table("notifications").select("*").eq("user_id", user_id).order("created_at", desc=True)
        if unread_only:
            query = query.eq("read", False)
        result = query.execute()
        return {"message": "Notification retrived successfully.", "notifications": result.data}

    @staticmethod
    @service_handler("Send Email Notification")
    async def send_email_notification(user_id: str, subject: str, body: str) -> None:
        # Fetch user email from Supabase
        user_resp = supabase.table("users").select("email").eq("id", user_id).single().execute()
        if not user_resp.data:
            return
        email = user_resp.data["email"]
        if not email:
            return
        # Send email
        await send_email(to_email=email, subject=subject, body=body)