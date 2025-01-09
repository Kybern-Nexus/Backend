#!/usr/bin/python3


from pydantic import BaseModel, Field
from typing import Optional, List
from uuid import UUID
from decimal import Decimal
from ...models.enums import ProductStatus


class ProductBase(BaseModel):
    name: str = Field(..., max_length=255)
    description: Optional[str] = None
    price: int = Field(..., ge=0)
    stock: int = Field(..., ge=0)
    category: str = Field(..., max_length=100)
    product_status: ProductStatus
    # owner_id: str = Field(...)
    # store_id: str = Field(...)


class ProductCreate(ProductBase):
    pass


class UploadProductDb(ProductBase):
    image_url: str
    # user_id: UUID


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    price: Optional[int] = Field(None, ge=0)
    stock: Optional[int] = Field(None, ge=0)
    category: Optional[str] = Field(None, max_length=100)
    # images: Optional[List[str]] = None


class ProductRead(UploadProductDb):
    pass

    class Config:
        from_attribute = True
