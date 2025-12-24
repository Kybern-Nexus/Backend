#!/usr/bin/python3

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.store.managers.category_manager import CategoryManager
from api.v1.app.store.schemas.requests.product import CategoryCreate, CategoryUpdate
from api.v1.utils.auth2 import oauth2_schema

router = APIRouter(prefix="/api/v1/category", tags=["Category Endpoints"])

@router.get("/")
async def list_categories(db: Session = Depends(get_db)):
    """List all categories for public discovery."""
    return await CategoryManager.get_all_categories(db)

@router.get("/{slug}")
async def get_category(slug: str, db: Session = Depends(get_db)):
    """Get category details by slug for public discovery."""
    return await CategoryManager.get_category_by_slug(slug, db)
