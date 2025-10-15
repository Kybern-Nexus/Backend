#!/usr/bin/python3


from pydantic import BaseModel, Field, HttpUrl
from typing import Optional
from api.v1.app.enums.enums import ProductStatus, CounterStrategy


class ProductBase(BaseModel):
    name: str = Field(..., max_length=100)
    image_url: HttpUrl
    description: Optional[str] = None
    price: int = Field(..., ge=0)
    stock: int = Field(..., ge=0)
    category: str = Field(..., max_length=50)
    product_status: Optional[ProductStatus] = Field(
        default=ProductStatus.available, description="Status of the product"
    )
    sku: Optional[str] = Field(
        None, max_length=30, description="Custom SKU if provided"
    )
    negotiable: bool = Field(
        default=False, description="Indicates if the product price is negotiable"
    )
    least_accepted_price: Optional[int] = Field(
        None, ge=0, description="Minimum price for negotiable products"
    )
    auto_counter_enabled: bool = Field(
        default=True,
        description="Enable auto-counter offers instead of manual seller intervention",
    )
    counter_strategy: Optional[CounterStrategy] = Field(
        default=CounterStrategy.conservative,
        description="Auto-counter behavior strategy (conservative, aggressive, fixed_step)",
    )

    # owner_id: str = Field(...)
    # store_id: str = Field(...)


class ProductCreate(ProductBase):
    pass


class ProductUpdate(ProductBase):
    pass
