"""authentication resource module."""

from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel
from typing import Any
from sqlalchemy.orm import Session
from api.v1.app.user.managers.auth_manager import AuthManager
from api.v1.app.user.schemas.requests.user import (
    UserRegister,
    SignInUser,
    CompleteProfileData,
)
from api.v1.utils.logger import logger
from api.v1.database.db import get_db
from fastapi.responses import JSONResponse
from api.v1.app.user.models.authentication_model import EmailInput

router = APIRouter(prefix="/api/v1/auth", tags=["User Authentication"])

ALLOWED_PROVIDERS = ["google", "facebook"]
# Pydantic Model for email input (used in sign-in OTP endpoint)


@router.post(
    "/register", status_code=status.HTTP_201_CREATED, summary="Create a new user"
)
async def register(user_details: UserRegister, db: Session = Depends(get_db)) -> dict:
    """register endpoint."""
    try:
        logger.info("Creating a new user.")
        result = await AuthManager.register(user_details.model_dump(), db)
        logger.info("User created successfully.")
        return result
    except ValueError as e:
        logger.error(f"Error creating user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/login", status_code=status.HTTP_200_OK, summary="Sign in using email and password"
)
async def login(user_details: SignInUser, db: Session = Depends(get_db)) -> Any:
    try:
        logger.info("Signing in user with email and password.")
        return await AuthManager.login(user_details.model_dump(), db)
    except ValueError as e:
        logger.error(f"Authentication failed: {str(e)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


@router.post(
    "/resend_verification_email",
    status_code=status.HTTP_200_OK,
    summary="Resend verification email",
)
async def resend_verification_email(user_data: EmailInput) -> Any:
    try:
        logger.info("Resending verification email.")
        return await AuthManager.resend_verification_email(user_data.model_dump())
    except ValueError as e:
        logger.error(f"Error resending verification email: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/log_out")
async def sign_out():
    return await AuthManager.sign_out()


@router.post(
    "/complete_profile",
    status_code=status.HTTP_200_OK,
    summary="Complete user profile",
    deprecated=True,
)
async def complete_social_auth_profile():
    raise HTTPException(
        status_code=status.HTTP_410_GONE, detail="This endpoint is deprecated."
    )


@router.post(
    "/verify_token",
    status_code=status.HTTP_200_OK,
    summary="Verify social auth token",
    deprecated=True,
)
async def verify_token():
    raise HTTPException(
        status_code=status.HTTP_410_GONE, detail="This endpoint is deprecated."
    )
