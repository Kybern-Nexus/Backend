from pydantic import BaseModel, Field, HttpUrl
from typing import Optional
from api.v1.app.enums.enums import StoreStatus
class StoreCreateRequest(BaseModel):
    store_name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    logo_url: Optional[HttpUrl] = None
    location: str = Field(..., min_length=1, max_length=255)
    store_status: Optional[StoreStatus] = StoreStatus.ACTIVE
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
    store_status: Optional[StoreStatus] = StoreStatus.ACTIVE
    class Config:
        from_attributes = True
