"""user manager."""

#!/usr/bin/python3

from fastapi import HTTPException, status
from api.v1.utils.decorators import service_handler
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User 
from api.v1.utils.logger import logger
from api.v1.app.user.schemas.responses.user import UserResponse


class UserManager:
    """This class is going to handle all user related logic"""

    @staticmethod
    @service_handler("Get user profile")
    async def get_user_profile(user_id: str, db: Session) -> dict:
        """Get the authenticated user's profile."""
        user = db.query(User).filter(User.id == user_id).first()

        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        store_id = db.execute(
            select(Store.id)
            .where(Store.owner_id == user.id, Store.deleted_at.is_(None))
            .limit(1)
        ).scalar_one_or_none()

        return {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role.name if user.role else None,
            "email_verified": user.email_verified,
            "auth_provider": user.auth_provider,
            "phone": user.phone,
            "has_password": bool(user.hashed_password),
            "has_store": store_id is not None,
            "store_id": str(store_id) if store_id else None,
            "created_at": user.created_at,
        }

    @staticmethod
    @service_handler("Update user profile")
    async def get_and_update_user(user_id: str, data_to_update: dict, db: Session) -> dict:
        """
        Fetches current user data and updates their profile in SQLAlchemy.
        """
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        # Normalize and check uniqueness if phone is being updated
        if data_to_update.get("phone"):
            from api.infrastructure.payluk_customers import CustomerProfile

            raw_phone = str(data_to_update["phone"]).strip()
            try:
                normalized_phone = CustomerProfile(
                    user.first_name or "User",
                    user.last_name or "Account",
                    user.email,
                    raw_phone,
                ).phone
            except ValueError:
                raise HTTPException(
                    status_code=422, detail="Enter a valid Nigerian phone number."
                ) from None
            phone_variants = (
                [
                    normalized_phone,
                    "+234" + normalized_phone[1:],
                    "234" + normalized_phone[1:],
                ]
                if normalized_phone.startswith("0") and len(normalized_phone) == 11
                else [normalized_phone]
            )
            duplicate = (
                db.query(User.id)
                .filter(
                    User.phone.in_(phone_variants),
                    User.id != user.id,
                    User.deleted_at.is_(None),
                )
                .first()
            )
            if duplicate:
                raise HTTPException(
                    status_code=409,
                    detail="This phone number is already linked to another account.",
                )
            data_to_update = {**data_to_update, "phone": normalized_phone}

        # Fields allowed to be updated
        allowed_fields = ["first_name", "last_name", "photo_url", "phone"]
        
        updated_any = False
        for key in allowed_fields:
            if key in data_to_update and data_to_update[key] not in [None, ""]:
                setattr(user, key, data_to_update[key])
                updated_any = True

        if updated_any:
            db.commit()
            db.refresh(user)

        return {
            "message": "User updated successfully",
            "user_data": {
                "id": user.id,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "photo_url": user.photo_url,
                "phone": user.phone,
                "role": user.role.name if user.role else None,
            },
        }

    @staticmethod
    @service_handler("Update user password")
    async def update_user_password(user_id: str, password_data: any, db: Session) -> dict:
        """
        Updates the user's password in SQLAlchemy.
        """
        from api.v1.utils.passwords import pwd_context

        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        # For logged-in password change, we usually check current password, 
        # but following existing logic (PasswordUpdate schema already validates matching new/confirm)
        user.hashed_password = pwd_context.hash(password_data.hashed_password)
        db.commit()

        return {
            "message": "User password updated successfully"
        }

        
   
