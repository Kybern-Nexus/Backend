#!/usr/bin/python3

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from ..managers.user_manager import AdminUserManager
from api.v1.utils.auth2 import oauth2_schema, is_admin
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/admin/users", tags=["Admin User Management"])

class UserStatusUpdate(BaseModel):
    is_active: bool

@router.get("/")
async def list_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """List all buyers and merchants."""
    is_admin(current_user)
    return await AdminUserManager.get_all_users(db, skip, limit)

@router.patch("/{user_id}/status")
async def update_user_status(
    user_id: str,
    status_data: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Enable or disable a user."""
    is_admin(current_user)
    return await AdminUserManager.toggle_user_status(user_id, status_data.is_active, db)
