"""Notifications persisted in the application database."""
from fastapi import HTTPException

from api.v1.app.notifications.notification_model import Notification
from api.v1.app.user.models.user_model import User
from api.v1.database.transactions import transactional, identifier, record
from api.v1.utils.decorators import service_handler
from api.v1.utils.email_sender import send_email
from api.v1.app.notifications.preferences import preferences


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
        if not preferences(db, identifier(data["user_id"]))["in_app"]:
            return {"message": "In-app notification disabled by recipient.", "status": "suppressed"}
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
    async def get_user_notifications(user_id, unread_only=False, *, limit=25, offset=0, db=None):
        query = db.query(Notification).filter(Notification.user_id == identifier(user_id))
        if not 1 <= limit <= 100 or offset < 0:
            raise HTTPException(422, "Invalid notification pagination.")
        total = query.count()
        unread_count = query.filter(Notification.read.is_(False)).count()
        if unread_only:
            query = query.filter(Notification.read.is_(False))
        filtered_total = unread_count if unread_only else total
        items = query.order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit).all()
        return {
            "message": "Notifications retrieved successfully.",
            "notifications": [record(n) for n in items],
            "total": total, "unread_count": unread_count,
            "filtered_total": filtered_total, "limit": limit, "offset": offset,
            "has_more": offset + len(items) < filtered_total,
        }

    @staticmethod
    @service_handler("Send email notification")
    @transactional
    async def send_email_notification(user_id, subject, body, *, db=None):
        user = db.get(User, identifier(user_id))
        if user is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if not preferences(db, user.id)["email"]:
            return {"message": "Email notification disabled by recipient.", "status": "suppressed"}
        accepted = await send_email(to_email=user.email, subject=subject, body=body)
        if not accepted:
            raise HTTPException(503, "Email notification could not be accepted. Please try again later.")
        return {"message": "Email notification accepted by SMTP.", "status": "accepted"}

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
        db.query(Notification).filter(
            Notification.user_id == identifier(user_id), Notification.read.is_(False)
        ).update({Notification.read: True}, synchronize_session=False)
        return {"message": "All notifications marked as read successfully."}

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
