#!/usr/bin/python3

from sqlalchemy.orm import Session
from fastapi import HTTPException, status
from api.v1.app.store.models.category_model import Category
from api.v1.utils.decorators import service_handler
import logging

logger = logging.getLogger(__name__)

class CategoryManager:
    @staticmethod
    @service_handler("Create category")
    async def create_category(category_data: dict, db: Session):
        if db.query(Category).filter(Category.slug == category_data.get("slug")).first():
            raise HTTPException(status_code=400, detail="Category with this slug already exists.")
        
        new_category = Category(**category_data)
        db.add(new_category)
        db.commit()
        db.refresh(new_category)
        return new_category

    @staticmethod
    @service_handler("Get all categories")
    async def get_all_categories(db: Session):
        return db.query(Category).filter(Category.parent_id == None).all()

    @staticmethod
    @service_handler("Get category by slug")
    async def get_category_by_slug(slug: str, db: Session):
        category = db.query(Category).filter(Category.slug == slug).first()
        if not category:
            raise HTTPException(status_code=404, detail="Category not found.")
        return category

    @staticmethod
    @service_handler("Update category")
    async def update_category(category_id: str, category_data: dict, db: Session):
        category = db.query(Category).filter(Category.id == category_id).first()
        if not category:
            raise HTTPException(status_code=404, detail="Category not found.")
        
        for key, value in category_data.items():
            if value is not None:
                setattr(category, key, value)
        
        db.commit()
        db.refresh(category)
        return category

    @staticmethod
    @service_handler("Delete category")
    async def delete_category(category_id: str, db: Session):
        category = db.query(Category).filter(Category.id == category_id).first()
        if not category:
            raise HTTPException(status_code=404, detail="Category not found.")
        
        db.delete(category)
        db.commit()
        return {"message": "Category deleted successfully."}
