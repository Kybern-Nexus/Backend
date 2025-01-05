from fastapi import APIRouter, HTTPException, status, Request, Depends
from pydantic import EmailStr, BaseModel
from typing import Any
from sqlalchemy.orm import Session
from ..managers.auth import AuthManager
from ..schemas.requests.user import UserRegister, SignInUser
from ...utils.logger import logger
from ...database.db import get_db

router = APIRouter(prefix="/api", tags=["User Authentication"])


# Pydantic Model for email input (used in sign-in OTP endpoint)
class EmailInput(BaseModel):
    email: EmailStr


@router.post("/user", status_code=status.HTTP_201_CREATED, summary="Create a new user")
async def create_user(user_details: UserRegister, db: Session = Depends(get_db)) -> dict:
    try:
        logger.info("Creating a new user.")
        result = await AuthManager.create_user(user_details.model_dump(), db)
        logger.info("User created successfully.")
        return result
    except ValueError as e:
        logger.error(f"Error creating user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.patch("/user/update", status_code=status.HTTP_200_OK, summary="Fetch or update user profile")
async def update_user_profile(user_id: str, request: Request) -> Any:
    try:
        update_data = await request.json()
        result = await AuthManager.get_and_update_user(user_id=user_id, data_to_update=update_data)
        return result
    except ValueError as e:
        logger.error(f"Error updating user profile: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/user/sign-in/password-email", status_code=status.HTTP_200_OK, summary="Sign in using email and password")
async def sign_in_user_with_password_email(user_details: SignInUser) -> Any:
    try:
        logger.info("Signing in user with email and password.")
        return await AuthManager.sign_in_user_with_passwd_and_email(user_details.model_dump())
    except ValueError as e:
        logger.error(f"Authentication failed: {str(e)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


@router.post("/user/reset-password", status_code=status.HTTP_200_OK, summary="Reset user password")
async def reset_password(email: EmailStr) -> Any:
    try:
        logger.info("Resetting password.")
        return await AuthManager.reset_password(email)
    except Exception as e:
        logger.error(f"Error resetting password: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
