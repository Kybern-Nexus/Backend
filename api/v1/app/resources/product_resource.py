#!/usr/bin/python3


from typing import List, Optional

from fastapi import APIRouter, status, File, UploadFile, Depends, Form, HTTPException, Query

from ..managers.product_manager import ProductManager
from ..schemas.requests.product import ProductUpdate, ProductCreate
from ...utils.auth2 import oauth2_schema

router = APIRouter(prefix="/api/product", tags=["Product Endpoints"])


@router.post("/create", status_code=status.HTTP_201_CREATED)
async def create_product(
        product_info: ProductCreate,
        current_user=Depends(oauth2_schema)
):

    return await ProductManager.upload_product(user_id=current_user.id, product_data=product_info.model_dump())


# image: UploadFile = File(...),
        # name: str = Form(...),
        # description: Optional[str] = Form(None),
        # price: float = Form(...),
        # category: str = Form(...),
        # stock: int = Form(...),
# try:
    #     product_data = ProductCreate(user_id=current_user, product_info=product_info)
    # except Exception as ex:
    #     raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(ex))


@router.get("/all")
async def list_products(current_user=Depends(oauth2_schema)):
    """
    List products with pagination, filtering, and search.
    """
    return await ProductManager.get_all_products(current_user.id)


@router.get("/{product_id}")
async def get_product(product_id):
    """Get details of a single product."""
    return await ProductManager.get_product_with_id(product_id)


@router.put("/{product_id}")
async def update_product(product_id, product_data: ProductUpdate, current_user=Depends(oauth2_schema)):
    """Update product details (Seller only)."""

    return await ProductManager.update_product(product_id=product_id, product_data=product_data.model_dump(), user_id=current_user.id)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id):
    """Delete a product (Seller only)."""
    return await ProductManager.delete_product(product_id)

@router.get("/filter/{query}", status_code=status.HTTP_200_OK)
async def filter_(
        name: Optional[str] = Query(None),
        category: Optional[str] = Query(None),
        price_min: Optional[int] = Query(None),
        price_max: Optional[int] = Query(None),
        current_user=Depends(oauth2_schema)
):
    return await ProductManager.filter_product(name=name, category=category,price_min=price_min, price_max=price_max, user_id=current_user.id)
