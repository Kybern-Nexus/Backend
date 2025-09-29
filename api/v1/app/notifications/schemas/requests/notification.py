from pydantic import BaseModel
from uuid import UUID
from typing import Optional


class NotificationCreate(BaseModel):
    user_id: UUID
    title: str
    body: str
    type: Optional[str] = "negotiation"  # Default type can be negotiation, system, etc.
