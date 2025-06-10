#!/usr/bin/python3


from pydantic import BaseModel, Field, HttpUrl
from typing import Optional, List
from uuid import UUID
from decimal import Decimal
from ...models.enums import ProductStatus


class ProductBase(BaseModel):
    name: str = Field(..., max_length=100)
    image_url: HttpUrl
    description: Optional[str] = None
    price: int = Field(..., ge=0)
    stock: int = Field(..., ge=0)
    category: str = Field(..., max_length=50)
    product_status: ProductStatus
    sku: Optional[str] = Field(None, max_length=30, description="Custom SKU if provided")
    negotiable: bool = Field(default=False, description="Indicates if the product price is negotiable")
    min_price: Optional[int] = Field(None, ge=0, description="Minimum price for negotiable products")

    # owner_id: str = Field(...)
    # store_id: str = Field(...)


class ProductCreate(ProductBase):
    pass


class ProductUpdate(ProductBase):

    pass
