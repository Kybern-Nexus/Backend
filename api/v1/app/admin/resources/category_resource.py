#!/usr/bin/python3

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.store.managers.category_manager import CategoryManager
from api.v1.app.store.schemas.requests.product import CategoryCreate, CategoryUpdate
from api.v1.utils.auth2 import oauth2_schema, is_admin

router = APIRouter(prefix="/api/v1/admin/category", tags=["Admin Category Management"])

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_category(
    category_data: CategoryCreate,
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Create a new global category."""
    is_admin(current_user)
    return await CategoryManager.create_category(category_data.model_dump(), db)

@router.patch("/{category_id}")
async def update_category(
    category_id: str,
    category_data: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Update an existing category."""
    is_admin(current_user)
    return await CategoryManager.update_category(category_id, category_data.model_dump(exclude_unset=True), db)

@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: str, 
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Delete a category."""
    is_admin(current_user)
    return await CategoryManager.delete_category(category_id, db)
