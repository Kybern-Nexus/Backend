#!/usr/bin/python3


from pydantic import BaseModel, Field, HttpUrl
from typing import Optional, List, Any, Dict
from uuid import UUID
from datetime import datetime
from api.v1.app.enums.enums import ProductStatus, CounterStrategy


class ProductImageSchema(BaseModel):
    url: str
    is_primary: bool = False
    alt_text: Optional[str] = None


class CategoryBase(BaseModel):
    name: str = Field(..., max_length=100)
    slug: str = Field(..., max_length=100)
    description: Optional[str] = None
    image_url: Optional[str] = None
    parent_id: Optional[UUID] = None


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    parent_id: Optional[UUID] = None


class ProductBase(BaseModel):
    name: str = Field(..., max_length=100)
    image_url: Optional[str] = None # Kept for backward compatibility
    images: Optional[List[ProductImageSchema]] = []
    description: Optional[str] = None
    price: int = Field(..., ge=0)
    discount_price: Optional[int] = Field(None, ge=0)
    stock: int = Field(..., ge=0)
    category: Optional[str] = Field(None, max_length=50) # old category field
    category_id: Optional[UUID] = None # new category link
    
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
    
    is_featured: bool = False
    featured_priority: int = 0
    tags: Optional[List[str]] = []
    attributes: Optional[Dict[str, Any]] = {}
    flash_sale_end: Optional[datetime] = None


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    images: Optional[List[ProductImageSchema]] = None
    description: Optional[str] = None
    price: Optional[int] = None
    discount_price: Optional[int] = None
    stock: Optional[int] = None
    category: Optional[str] = None
    category_id: Optional[UUID] = None
    product_status: Optional[ProductStatus] = None
    sku: Optional[str] = None
    negotiable: Optional[bool] = None
    least_accepted_price: Optional[int] = None
    auto_counter_enabled: Optional[bool] = None
    counter_strategy: Optional[CounterStrategy] = None
    is_featured: Optional[bool] = None
    featured_priority: Optional[int] = None
    tags: Optional[List[str]] = None
    attributes: Optional[Dict[str, Any]] = None
    flash_sale_end: Optional[datetime] = None
