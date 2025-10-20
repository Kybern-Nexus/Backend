"""authentication manager module."""

import logging
from operator import is_
from dotenv import load_dotenv
from fastapi import HTTPException, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from api.v1.utils.decorators import service_handler
from api.supabase.supabase_client import supabase
from api.v1.app.user.models.user_model import User  # Assuming you have a User model
from api.v1.utils.jwt_handler import create_access_token
from datetime import datetime, timedelta
from utils.email_verification import send_verification_email
import jwt
from dotenv import load_dotenv
import os

load_dotenv()

# from api.v1.utils.email_sender import send_email # For email verification

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = os.environ.get("SECRET_KEY")
ALGORITHM = "HS256"

# Load env vars
load_dotenv()

logger = logging.getLogger(__name__)


class AuthManager:
    """authentication manager class."""

    @staticmethod
    @service_handler("Register user")
    async def register(user_data: dict, db: Session) -> dict:
        """register user."""
        existing_user = db.query(User).filter(User.email == user_data["email"]).first()
        if existing_user:
            raise HTTPException(
                status_code=400, detail="User with this email already exists."
            )

        hashed_password = pwd_context.hash(user_data["hashed_password"])
        new_user = User(
            email=user_data["email"],
            hashed_password=hashed_password,
            first_name=user_data.get("first_name"),
            last_name=user_data.get("last_name"),
            phone=user_data.get("phone"),
            role=user_data.get("role", "buyer"),
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

        token_data = {
            "sub": new_user.email,
            "exp": datetime.utcnow() + timedelta(hours=1),
        }
        token = jwt.encode(token_data, SECRET_KEY, ALGORITHM)
        verification_link = f"http://localhost:8000/verify-email?token={token}"
        send_verification_email(new_user.email, verification_link)

        return {
            "message": "User created successfully",
            "user_data": {
                "id": new_user.id,
                "email": new_user.email,
                "first_name": new_user.first_name,
                "last_name": new_user.last_name,
            },
        }

    @staticmethod
    @service_handler("Resend verification email")
    async def resend_verification_email(user_data: dict, token: str) -> dict:
        """resend verification email."""
        verification_link = f"http://localhost:8000/verify-email/?token={token}"
        send_verification_email(user_data["email"], verification_link)
        logger.warning("resend_verification_email is not implemented yet.")
        return {"message": "Verification email resent successfully."}

    @staticmethod
    @service_handler("Login user")
    async def login(user_data: dict, db: Session) -> dict:
        """login."""
        user = db.query(User).filter(User.email == user_data["email"]).first()

        if not user or not pwd_context.verify(
            user_data["hashed_password"], user.hashed_password
        ):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        if user.is_verified is False:
            raise HTTPException(status_code=401, detail="User email is not verified")

        access_token = create_access_token(data={"sub": str(user.id)})
        return {
            "message": "User logged in successfully",
            "access_token": access_token,
            "token_type": "bearer",
        }

    @staticmethod
    @service_handler("Logout user")
    async def sign_out():
        """sign out."""
        return {
            "message": "User signed out successfully. Please clear the token on the client."
        }

    @staticmethod
    @service_handler("Get user from token")
    def get_user_from_token(access_token: str) -> dict:
        """get user from token."""

        raise NotImplementedError(
            "This method is deprecated. Use a dependency injection for user retrieval."
        )
