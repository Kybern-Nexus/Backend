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
    - To upload a single product, provide a JSON object.
    - To upload multiple products, provide a JSON array of objects.
    """
    if isinstance(product_info, list):
        # Handle bulk upload
        product_data_list = [p.model_dump() for p in product_info]
        for p_data in product_data_list:
            p_data["image_url"] = str(p_data["image_url"])
        return await ProductManager.upload_product(
            user_id=current_user.id, product_data=product_data_list, db=db
        )
    else:
        # Handle single product upload
        product_data = product_info.model_dump()
        product_data["image_url"] = str(product_info.image_url)
        return await ProductManager.upload_product(
            user_id=current_user.id, product_data=product_data, db=db
        )


@router.get("/all")
async def list_products(
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """
    List products with pagination, filtering, and search.
    """
    return await ProductManager.get_all_products(current_user.id, db)


@router.get("/{product_id}")
async def get_product(
    product_id,
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """Get details of a single product."""
    return await ProductManager.get_product_with_id(product_id, db)


@router.put("/{product_id}")
async def update_product(
    product_id,
    product_data: ProductUpdate,
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    product_data.image_url = str(product_data.image_url)
    """Update product details (Seller only)."""

    return await ProductManager.update_product(
        product_id=product_id,
        product_data=product_data.model_dump(),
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


@router.get("/filter/{query}", status_code=status.HTTP_200_OK)
async def filter_(
    name: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    price_min: Optional[int] = Query(None),
    price_max: Optional[int] = Query(None),
    sku: Optional[str] = Query(None),
    negotiable: Optional[bool] = Query(None),
    current_user=Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """filter products endpoint."""
    return await ProductManager.filter_product(
        name=name,
        category=category,
        price_min=price_min,
        price_max=price_max,
        sku=sku,
        negotiable=negotiable,
        user_id=current_user.id,
        db=db,
    )
