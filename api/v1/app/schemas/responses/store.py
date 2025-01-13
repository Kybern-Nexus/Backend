from pydantic import BaseModel, HttpUrl
from uuid import UUID
from enum import Enum
from datetime import datetime
from typing import Optional



class StoreResponse(BaseModel):
    id: UUID
    store_name: str
    description: str | None = None
    logo_url: Optional[str]
    location: str
    store_status: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
