"""notification resources module."""

# resources/notifications.py
from fastapi import APIRouter, Depends, Query, HTTPException, Response, Request
from api.v1.app.notifications.schemas.requests.notification import NotificationCreate
from api.v1.app.notifications.schemas.reponses.notification import MessageResponse
from api.v1.app.notifications.notification_manager import NotificationManager
from api.v1.utils.auth2 import oauth2_schema

from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import PRIVATE
from api.v1.app.notifications import preferences as choices, push

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


@router.get("", status_code=200)
async def get_notifications(
    response: Response,
    unread_only: bool = Query(False),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user=Depends(oauth2_schema),
):
    """get notifications endpoint."""
    response.headers.update(PRIVATE)
    return await NotificationManager.get_user_notifications(
        str(current_user.id), unread_only, limit=limit, offset=offset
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


@router.get("/preferences")
def notification_preferences(response: Response, current_user=Depends(oauth2_schema), db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return choices.preferences(db, current_user.id)


@router.put("/preferences")
def save_notification_preferences(body: choices.PreferenceUpdate, response: Response, current_user=Depends(oauth2_schema), db: Session = Depends(get_db)):
    result = choices.update_preferences(db, current_user.id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/push")
def push_status(request: Request, response: Response, user=Depends(oauth2_schema), db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return push.subscription_status(db, user.id, request.state.browser_session.id)


@router.put("/push")
def register_push(body: push.RegistrationInput, request: Request, response: Response, user=Depends(oauth2_schema), db: Session = Depends(get_db)):
    if body.registration_token != request.state.browser_session.csrf_nonce:
        raise HTTPException(409, "Sign-in changed. Reload browser notification settings.")
    result = push.subscribe(db, user.id, request.state.browser_session.id, body.subscription)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.delete("/push")
def remove_push(request: Request, response: Response, user=Depends(oauth2_schema), db: Session = Depends(get_db)):
    result = push.unsubscribe(db, user.id, request.state.browser_session.id)
    db.commit()
    response.headers.update(PRIVATE)
    return result
