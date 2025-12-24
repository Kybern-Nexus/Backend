#!/usr/bin/python3

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from api.v1.app.user.models.user_model import User
from api.v1.utils.decorators import service_handler
import logging

logger = logging.getLogger(__name__)

class AdminUserManager:
    @staticmethod
    @service_handler("Admin List All Users")
    async def get_all_users(db: Session, skip: int = 0, limit: int = 20):
        """List all users (buyers, merchants, unset)."""
        users = db.query(User).offset(skip).limit(limit).all()
        total = db.query(User).count()
        
        return {
            "total": total,
            "skip": skip,
            "limit": limit,
            "users": [
                {
                    "id": str(user.id),
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "role": user.role.value if user.role else "UNSET",
                    "is_active": user.is_active,
                    "created_at": user.created_at
                } for user in users
            ]
        }

    @staticmethod
    @service_handler("Admin Toggle User Status")
    async def toggle_user_status(user_id: str, is_active: bool, db: Session):
        """Enable or disable a user account."""
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        
        user.is_active = is_active
        db.commit()
        db.refresh(user)
        
        return {
            "message": f"User status updated to {'active' if is_active else 'inactive'}",
            "user": {
                "id": str(user.id),
                "email": user.email,
                "is_active": user.is_active
            }
        }
