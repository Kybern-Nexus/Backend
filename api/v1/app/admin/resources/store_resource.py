#!/usr/bin/python3

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from ..managers.store_manager import AdminStoreManager
from api.v1.app.enums.enums import StoreStatus
from api.v1.utils.auth2 import oauth2_schema, is_admin
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/admin/stores", tags=["Admin Store Management"])

class StoreStatusUpdate(BaseModel):
    status: StoreStatus

@router.get("/")
async def list_stores(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """List all stores on the platform."""
    is_admin(current_user)
    return await AdminStoreManager.get_all_stores(db, skip, limit)

@router.patch("/{store_id}/status")
async def update_store_status(
    store_id: str,
    status_data: StoreStatusUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Approve, Suspend, or Deactivate a store."""
    is_admin(current_user)
    return await AdminStoreManager.update_store_status(store_id, status_data.status, db)
