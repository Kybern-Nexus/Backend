"""product resources module."""
#!/usr/bin/python3

from typing import Optional, List, Union

from fastapi import APIRouter, status, Depends, Query

from api.v1.app.store.managers.product_manager import ProductManager
from api.v1.app.store.schemas.requests.product import ProductUpdate, ProductCreate
from api.v1.utils.auth2 import oauth2_schema

from api.v1.database.db import get_db
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/v1/product", tags=["Product Endpoints"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_product(
    product_info: Union[ProductCreate, List[ProductCreate]],
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """
    Upload one or more products.
    """
    if isinstance(product_info, list):
        product_data_list = [p.model_dump() for p in product_info]
        return await ProductManager.upload_product(
            user_id=current_user.id, product_data=product_data_list, db=db
        )
    else:
        return await ProductManager.upload_product(
            user_id=current_user.id, product_data=product_info.model_dump(), db=db
        )


@router.get("/all")
async def list_products(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """List products of the current user."""
    return await ProductManager.filter_product(
        name=None, category=None, price_min=None, price_max=None,
        sku=None, negotiable=None, user_id=current_user.id, db=db,
        page=page, size=size
    )


@router.get("/{product_id}")
async def get_product(
    product_id,
    db: Session = Depends(get_db),
):
    """Get details of a single product."""
    return await ProductManager.get_product_with_id(product_id, db)


@router.patch("/{product_id}")
async def update_product(
    product_id,
    product_data: ProductUpdate,
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """Update product details (Seller only)."""
    return await ProductManager.update_product(
        product_id=product_id,
        product_data=product_data.model_dump(exclude_unset=True),
        user_id=current_user.id,
        db=db,
    )


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id,
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """Delete a product (Seller only)."""
    return await ProductManager.delete_product(
        product_id=product_id, user_id=current_user.id, db=db
    )


@router.get("/search/query", status_code=status.HTTP_200_OK)
async def search_products(
    name: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    category_id: Optional[str] = Query(None),
    price_min: Optional[int] = Query(None),
    price_max: Optional[int] = Query(None),
    sku: Optional[str] = Query(None),
    negotiable: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Global search and filter for products."""
    return await ProductManager.filter_product(
        name=name,
        category=category,
        category_id=category_id,
        price_min=price_min,
        price_max=price_max,
        sku=sku,
        negotiable=negotiable,
        user_id=None, # Global search
        db=db,
        page=page,
        size=size
    )
