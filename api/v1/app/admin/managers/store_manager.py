#!/usr/bin/python3

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from api.v1.utils.decorators import service_handler
import logging

logger = logging.getLogger(__name__)

class AdminStoreManager:
    @staticmethod
    @service_handler("Admin List All Stores")
    async def get_all_stores(db: Session, skip: int = 0, limit: int = 20):
        """List all stores on the platform."""
        stores = db.query(Store).offset(skip).limit(limit).all()
        total = db.query(Store).count()
        
        return {
            "total": total,
            "skip": skip,
            "limit": limit,
            "stores": [
                {
                    "id": str(store.id),
                    "name": store.store_name,
                    "owner_id": str(store.owner_id),
                    "status": store.store_status.value,
                    "created_at": store.created_at
                } for store in stores
            ]
        }

    @staticmethod
    @service_handler("Admin Update Store Status")
    async def update_store_status(store_id: str, new_status: StoreStatus, db: Session):
        """Approve, Suspend, or Deactivate a store."""
        store = db.query(Store).filter(Store.id == store_id).first()
        if not store:
            raise HTTPException(status_code=404, detail="Store not found.")
        
        store.store_status = new_status
        db.commit()
        db.refresh(store)
        
        return {
            "message": f"Store status updated to {new_status.value}",
            "store": {
                "id": str(store.id),
                "name": store.store_name,
                "status": store.store_status.value
            }
        }
