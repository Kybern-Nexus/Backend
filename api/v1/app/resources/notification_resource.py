# resources/notifications.py
from fastapi import APIRouter, Depends, Query
from ..schemas.requests.notification import NotificationCreate
from ..managers.notification_manager import NotificationManager
from ...utils.auth2 import oauth2_schema

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])

@router.get("", status_code=200)
async def get_notifications(
    unread_only: bool = Query(False),
    current_user=Depends(oauth2_schema)
):
    return await NotificationManager.get_user_notifications(str(current_user.id), unread_only)

@router.post("/send", status_code=201)
async def send_notification(notification: NotificationCreate):
    return await NotificationManager.create_notification(notification.model_dump())
