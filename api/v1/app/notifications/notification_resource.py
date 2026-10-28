"""notification resources module."""

# resources/notifications.py
from fastapi import APIRouter, Depends, Query, HTTPException
from api.v1.app.notifications.schemas.requests.notification import NotificationCreate
from api.v1.app.notifications.schemas.reponses.notification import MessageResponse
from api.v1.app.notifications.notification_manager import NotificationManager
from api.v1.utils.auth2 import oauth2_schema

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


@router.get("", status_code=200)
async def get_notifications(
    unread_only: bool = Query(False), current_user=Depends(oauth2_schema)
):
    """get notifications endpoint."""
    return await NotificationManager.get_user_notifications(
        str(current_user.id), unread_only
    )


@router.post("/send", status_code=201)
async def send_notification(
    notification: NotificationCreate, current_user=Depends(oauth2_schema)
):
    # Browser principals cannot forge platform events, including for themselves.
    raise HTTPException(403, "Notification publishing is unavailable")


@router.post("/email", status_code=201)
async def send_email_notification(
    user_id: str, subject: str, body: str, current_user=Depends(oauth2_schema)
):
    """Email dispatch belongs to trusted internal workflows, never browser input."""
    raise HTTPException(403, "Notification publishing is unavailable")


@router.post("/read", status_code=200, response_model=MessageResponse)
async def mark_notification_as_read(
    notification_id: str, current_user=Depends(oauth2_schema)
):
    """mark notification as read endpoint."""
    return await NotificationManager.mark_notification_as_read(
        notification_id, str(current_user.id)
    )


@router.post("/read_all", status_code=200, response_model=MessageResponse)
async def mark_all_notifications_as_read(current_user=Depends(oauth2_schema)):
    """mark all notifications as read endpoint."""
    return await NotificationManager.mark_all_notifications_as_read(
        str(current_user.id)
    )


@router.delete("/delete/{notification_id}", status_code=204)
async def delete_notification(
    notification_id: str, current_user=Depends(oauth2_schema)
):
    """delete notification endpoint."""
    return await NotificationManager.delete_notification(
        notification_id, str(current_user.id)
    )


@router.delete("/delete_all", status_code=204)
async def delete_all_notifications(current_user=Depends(oauth2_schema)):
    """delete all notifications endpoint."""
    return await NotificationManager.delete_all_notifications(str(current_user.id))
