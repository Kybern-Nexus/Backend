"""Notifications persisted in the application database."""
from fastapi import HTTPException

from api.v1.app.notifications.notification_model import Notification
from api.v1.app.user.models.user_model import User
from api.v1.database.transactions import transactional, identifier, record
from api.v1.utils.decorators import service_handler
from api.v1.utils.email_sender import send_email


def owned_notification(db, notification_id, user_id):
    item = db.query(Notification).filter(
        Notification.id == identifier(notification_id),
        Notification.user_id == identifier(user_id),
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return item


class NotificationManager:
    @staticmethod
    @service_handler("Create notification")
    @transactional
    async def create_notification(data, *, db=None):
        notification = Notification(
            user_id=identifier(data["user_id"]), title=data["title"], body=data["body"],
            type=data.get("type", "negotiation"), read=False,
        )
        db.add(notification)
        db.flush()
        return {"message": "Notification created successfully."}

    @staticmethod
    @service_handler("Get notifications")
    @transactional
    async def get_user_notifications(user_id, unread_only=False, *, db=None):
        query = db.query(Notification).filter(Notification.user_id == identifier(user_id))
        if unread_only:
            query = query.filter(Notification.read.is_(False))
        items = query.order_by(Notification.created_at.desc()).all()
        return {"message": "Notifications retrieved successfully.", "notifications": [record(n) for n in items]}

    @staticmethod
    @service_handler("Send email notification")
    @transactional
    async def send_email_notification(user_id, subject, body, *, db=None):
        user = db.get(User, identifier(user_id))
        if user is None:
            raise HTTPException(status_code=404, detail="User not found.")
        await send_email(to_email=user.email, subject=subject, body=body)
        return {"message": "Email notification sent successfully."}

    @staticmethod
    @service_handler("Mark notification as read")
    @transactional
    async def mark_notification_as_read(notification_id, user_id, *, db=None):
        item = owned_notification(db, notification_id, user_id)
        item.read = True
        db.flush()
        return {"message": "Notification marked as read successfully.", "data": [record(item)]}

    @staticmethod
    @service_handler("Mark all notifications as read")
    @transactional
    async def mark_all_notifications_as_read(user_id, *, db=None):
        items = db.query(Notification).filter(Notification.user_id == identifier(user_id)).all()
        for item in items:
            item.read = True
        db.flush()
        return {"message": "All notifications marked as read successfully.", "data": [record(n) for n in items]}

    @staticmethod
    @service_handler("Delete notification")
    @transactional
    async def delete_notification(notification_id, user_id, *, db=None):
        db.delete(owned_notification(db, notification_id, user_id))
        return {"message": "Notification deleted successfully."}

    @staticmethod
    @service_handler("Delete all notifications")
    @transactional
    async def delete_all_notifications(user_id, *, db=None):
        db.query(Notification).filter(Notification.user_id == identifier(user_id)).delete()
        return {"message": "All notifications deleted successfully."}
