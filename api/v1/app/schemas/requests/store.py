from pydantic import BaseModel, Field, HttpUrl
from typing import Optional
from enum import Enum


class StoreStatusEnum(str, Enum):
    active = 'active'
    inactive = 'inactive'
    suspended = 'suspended'


class StoreCreateRequest(BaseModel):
    store_name: str = Field(..., min_length=1, max_length=100)  
    description: Optional[str] = None
    logo_url: Optional[HttpUrl] = None
    store_status: Optional[StoreStatusEnum] = StoreStatusEnum.active  # Default to 'active'

    class Config:
        from_attributes = True


class StoreUpdateRequest(BaseModel):
    store_name: Optional[str] = Field(None, min_length=1, max_length=100)  # Optional for updating
    description: Optional[str] = None
    logo_url: Optional[HttpUrl] = None
    store_status: Optional[StoreStatusEnum] = None  

    class Config:
        from_attributes = True