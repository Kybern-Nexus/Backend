"""authentication manager module."""

import logging
import os
import secrets
from dotenv import load_dotenv
from fastapi import HTTPException, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from api.v1.utils.decorators import service_handler
from api.supabase.supabase_client import supabase, service_client

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Load env vars
load_dotenv()

logger = logging.getLogger(__name__)


class AuthManager:
    """authentication manager class."""

    @staticmethod
    @service_handler("Register user")
    async def register(user_data: dict, db: Session) -> dict:
        """register user."""
        existing_user = (
            supabase.table("users")
            .select("*")
            .eq("email", user_data["email"])
            .execute()
        )
        if existing_user.data:
            raise HTTPException(
                status_code=400, detail="User with this email already exists."
            )

        response = supabase.auth.sign_up(
            {
                "email": user_data["email"],
                "password": user_data["hashed_password"],
                "phone": user_data["phone"],
                "options": {
                    "email_redirect_to": "https://martsplaza-frontend.onrender.com/verifysuccessful",
                    "data": {
                        "first_name": user_data.get("first_name"),
                        "last_name": user_data.get("last_name"),
                        "phone": user_data.get("phone"),
                        "role": user_data.get("role", "buyer"),
                    },
                },
            }
        )

        if not response.user:
            raise HTTPException(
                status_code=400, detail="Failed to create user in Supabase Auth."
            )

        return {
            "message": "User created successfully",
            "user_data": response.user.user_metadata,
        }

    @staticmethod
    @service_handler("Resend verification email")
    async def resend_verification_email(user_data: dict) -> dict:
        """resend verification email."""
        response = supabase.auth.resend(
            {
                "type": "signup",
                "email": user_data["email"],
                "options": {
                    "email_redirect_to": "https://martsplaza-frontend.onrender.com/verifysuccessful"
                },
            }
        )

        if response.error:
            raise HTTPException(status_code=400, detail=response.error.message)
        return {"message": "Verification email resent successfully."}

    @staticmethod
    @service_handler("Login user")
    async def login(user_data: dict) -> dict:
        """login."""
        response = supabase.auth.sign_in_with_password(
            {"email": user_data["email"], "password": user_data["hashed_password"]}
        )
        if not response.user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return {
            "message": "User logged in successfully",
            "user_data": response.user.__dict__ if response.user else None,
            "session": response.session.__dict__ if response.session else None,
        }

    @staticmethod
    @service_handler("Logout user")
    async def sign_out():
        """sign out."""
        return supabase.auth.sign_out()

    @staticmethod
    @service_handler("Complete social auth login profile")
    async def complete_social_auth_profile(user_data: dict, db: Session) -> dict:
        """complete social auth profile."""
        access_token = user_data.get("access_token")
        if not access_token:
            raise HTTPException(status_code=400, detail="Access token is required")

        user = supabase.auth.get_user(access_token)
        if not user or not user.user:
            raise HTTPException(status_code=404, detail="User not found")

        user_metadata = {
            "first_name": user_data.get("first_name"),
            "last_name": user_data.get("last_name"),
            "phone": user_data.get("phone"),
            "role": user_data.get("role", "buyer"),
            "photo_url": user_data.get("photo_url"),
            # "hashed_password": user_data.get("hashed_password")
        }

        updated_user = service_client.auth.admin.update_user_by_id(
            user.user.id,
            {"password": user_data.get("hashed_password"), "data": user_metadata},
        )

        if updated_user.error:
            raise HTTPException(status_code=400, detail=updated_user.error.message)

        return {
            "message": "Profile updated successfully",
            "user_data": updated_user.data,
        }

    @staticmethod
    @service_handler("Get user from token")
    def get_user_from_token(access_token: str) -> dict:
        """get user from token."""
        user = supabase.auth.get_user(access_token)
        if not user or not user.user:
            raise HTTPException(status_code=404, detail="User not found")
        return {
            "id": user.user.id,
            "email": user.user.email,
            "phone": user.user.phone,
            "first_name": user.user.user_metadata.get("first_name"),
            "last_name": user.user.user_metadata.get("last_name"),
            "role": user.user.user_metadata.get("role", "buyer"),
        }
