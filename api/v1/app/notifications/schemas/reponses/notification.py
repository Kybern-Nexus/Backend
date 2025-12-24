from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import Optional


class NotificationResponse(BaseModel):
    id: UUID = Field(..., description="Unique identifier for the notification")
    user_id: UUID = Field(..., description="ID of the user receiving the notification")
    title: str = Field(..., description="Title of the notification")
    body: str = Field(..., description="Content of the notification")
    type: Optional[str] = Field(
        "negotiation", description="Type of notification, e.g., negotiation, system"
    )
    read: bool = Field(
        False,
        description="Indicates whether the notification has been read by the user",
    )
    created_at: datetime = Field(
        ..., description="Timestamp when the notification was created"
    )

    class Config:
        from_attributes = True


class MessageResponse(BaseModel):
    message: str = Field(
        ..., description="Response message indicating the result of the operation"
    )
