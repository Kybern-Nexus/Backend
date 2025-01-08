#!/usr/bin/python3


from typing import List, Optional

from fastapi import APIRouter, status, File, UploadFile, Depends, Form, HTTPException

from ..managers.product_manager import ProductManager
from ..schemas.requests.product import ProductRead, ProductCreate
from ...utils.auth2 import oauth2_schema

router = APIRouter(prefix="/api/v1", tags=["Product Endpoints"])


@router.post("/products", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
async def create_product(
        image: UploadFile = File(...),
        name: str = Form(...),
        description: Optional[str] = Form(None),
        price: float = Form(...),
        category: str = Form(...),
        stock: int = Form(...),
        current_user=Depends(oauth2_schema)
):
    try:

        product_data = ProductCreate(name=name, description=description, price=price, category=category, stock=stock)
    except Exception as ex:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(ex))

    return await ProductManager.upload_product(file=image, user_id=current_user.id, product_data=product_data)


@router.get("/products", response_model=List[ProductRead])
async def list_products():
    """
    List products with pagination, filtering, and search.
    """
    return await ProductManager.list_products()


@router.get("/products/{product_id}", response_model=ProductRead)
async def get_product(product_id):
    """Get details of a single product."""
    return await ProductManager.get_product(product_id)


@router.put("/products/{product_id}", response_model=ProductRead)
async def update_product(product_id, product_data):
    """Update product details (Seller only)."""
    return await ProductManager.update_product(product_id, product_data)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id):
    """Delete a product (Seller only)."""
    return await ProductManager.delete_product(product_id)

