"""Recipient-owned delivery choices; browser consent is a separate capability."""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, func, select
from sqlalchemy.dialects.postgresql import UUID, insert

from api.v1.database.db import Base


class NotificationPreferences(Base):
    __tablename__ = "notification_preferences"
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    in_app = Column(Boolean, nullable=False, server_default="true")
    email = Column(Boolean, nullable=False, server_default="true")
    revision = Column(Integer, nullable=False, server_default="0")
    updated_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    in_app: StrictBool
    email: StrictBool
    expected_revision: int = Field(ge=0, strict=True)


def preferences(db, user_id):
    row = db.get(NotificationPreferences, user_id)
    from api.v1.app.notifications.push import configuration

    return {
        "in_app": row.in_app if row else True,
        "email": row.email if row else True,
        "revision": row.revision if row else 0,
        "push_available": configuration()["delivery_available"],
    }


def update_preferences(db, user_id, body):
    # Serialize both first writes and later edits; a stale browser tab cannot
    # silently re-enable a channel disabled in another tab.
    db.execute(
        insert(NotificationPreferences).values(user_id=user_id).on_conflict_do_nothing()
    )
    row = db.scalar(
        select(NotificationPreferences)
        .where(NotificationPreferences.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row.revision != body.expected_revision:
        raise HTTPException(
            409, "Notification preferences changed. Reload and try again."
        )
    row.in_app = body.in_app
    row.email = body.email
    row.revision += 1
    row.updated_at = func.now()
    db.flush()
    return preferences(db, user_id)
