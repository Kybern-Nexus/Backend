from pydantic import BaseModel, Field, HttpUrl
from typing import Optional
from enum import Enum


class StoreStatusEnum(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"


class StoreCreateRequest(BaseModel):
    store_name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    logo_url: Optional[HttpUrl] = None
    location: str = Field(..., min_length=1, max_length=255)
    store_status: Optional[StoreStatusEnum] = (
        StoreStatusEnum.ACTIVE
    )  # Default to 'active'
    location: Optional[str] = None

    class Config:
        from_attributes = True


class StoreUpdateRequest(BaseModel):
    store_name: Optional[str] = Field(
        None, min_length=1, max_length=100
    )  # Optional for updating
    description: Optional[str] = None
    logo_url: Optional[HttpUrl] = None
    location: Optional[str] = Field(None, description="Updated location.")

    class Config:
        from_attributes = True
