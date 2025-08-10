# resources/notifications.py
from fastapi import APIRouter, Depends, Query
from ..schemas.requests.notification import NotificationCreate
from ..schemas.responses.notification import NotificationResponse, MessageResponse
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

@router.post("/email", status_code=201)
async def send_email_notification(
    user_id: str,
    subject: str,
    body: str
):
    return await NotificationManager.send_email_notification(user_id, subject, body)

@router.post("/read", status_code=200, response_model=MessageResponse)
async def mark_notification_as_read(
    notification_id: str,
    current_user=Depends(oauth2_schema)
):
    return await NotificationManager.mark_notification_as_read(notification_id, str(current_user.id))

@router.post("/read_all", status_code=200, response_model=MessageResponse)
async def mark_all_notifications_as_read(
    current_user=Depends(oauth2_schema)
):
    return await NotificationManager.mark_all_notifications_as_read(str(current_user.id))

@router.delete("/delete/{notification_id}", status_code=204)
async def delete_notification(
    notification_id: str,
    current_user=Depends(oauth2_schema)
):
    return await NotificationManager.delete_notification(notification_id, str(current_user.id))

@router.delete(
    "/delete_all",
    status_code=204,
    summary="Delete all notifications",
    description="Deletes all notifications for the authenticated user."
)
async def delete_all_notifications(
    current_user=Depends(oauth2_schema)
):
    return await NotificationManager.delete_all_notifications(str(current_user.id))