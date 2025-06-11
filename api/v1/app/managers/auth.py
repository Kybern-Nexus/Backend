import logging
import os
import secrets
from dotenv import load_dotenv
from fastapi import HTTPException, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from ...utils.decorators import service_handler
from ....supabase.supabase_client import supabase

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Load env vars
load_dotenv()

logger = logging.getLogger(__name__)


class AuthManager:

    @staticmethod
    @service_handler("Register user")
    async def register(user_data: dict, db: Session) -> dict:
        existing_user = supabase.table("users").select("*").eq("email", user_data["email"]).execute()
        if existing_user.data:
            raise HTTPException(status_code=400, detail="User with this email already exists.")

        response = supabase.auth.sign_up({
            "email": user_data["email"],
            "password": user_data["hashed_password"],
            "phone": user_data["phone"],
            "options": {
                "email_redirect_to": "https://martsplaza-frontend.onrender.com/verifysuccessful",
                "data": {
                    "first_name": user_data.get("first_name"),
                    "last_name": user_data.get("last_name"),
                    "phone": user_data.get("phone"),
                    "role": user_data.get("role", "buyer")
                }
            }
        })

        if not response.user:
            raise HTTPException(status_code=400, detail="Failed to create user in Supabase Auth.")

        return {
            "message": "User created successfully",
            "user_data": response.user.user_metadata
        }

    @staticmethod
    @service_handler("Resend verification email")
    async def resend_verification_email(user_data: dict) -> dict:
        response = supabase.auth.resend({
            "type": "signup",
            "email": user_data["email"],
            "options": {
                "email_redirect_to": "https://martsplaza-frontend.onrender.com/verifysuccessful"
            }
        })

        if response.error:
            raise HTTPException(status_code=400, detail=response.error.message)
        return {"message": "Verification email resent successfully."}

    @staticmethod
    @service_handler("Login user")
    async def login(user_data: dict) -> dict:
        response = supabase.auth.sign_in_with_password({
            "email": user_data["email"],
            "password": user_data["hashed_password"]
        })
        if not response.user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return {
            "message": "User logged in successfully",
            "user_data": response.user.__dict__ if response.user else None,
            "session": response.session.__dict__ if response.session else None
        }

    @staticmethod
    @service_handler("Logout user")
    async def sign_out():
        return supabase.auth.sign_out()

    # @staticmethod
    # @service_handler("Social auth login")
    # def social_auth_login(provider: str):
    #     if provider not in ["google", "facebook"]:
    #         raise HTTPException(status_code=400, detail="Invalid provider")

    #     state = secrets.token_urlsafe(16)
    #     redirect_url = os.getenv("SUPABASE_URL")
    #     auth_response = supabase.auth.sign_in_with_oauth({
    #         "provider": provider,
    #         "options": {
    #             "redirect_to": f"{redirect_url}/auth/v1/callback?state={state}",
    #             "scopes": "email profile",
    #             "query_params": {
    #                 "state": state,
    #                 "access_type": "offline",
    #                 "prompt": "consent"
    #             }
    #         }
    #     })

    #     if not auth_response.url:
    #         raise HTTPException(status_code=500, detail="Failed to initialize social authentication")

    #     return auth_response.url, state

    @staticmethod
    @service_handler("Get user from token")
    def get_user_from_token(access_token: str) -> dict:
        user = supabase.auth.get_user(access_token)
        if not user or not user.user:
            raise HTTPException(status_code=404, detail="User not found")
        return {
            "id": user.user.id,
            "email": user.user.email,
            "phone": user.user.phone,
            "first_name": user.user.user_metadata.get("first_name"),
            "last_name": user.user.user_metadata.get("last_name"),
            "role": user.user.user_metadata.get("role", "buyer")
        }

