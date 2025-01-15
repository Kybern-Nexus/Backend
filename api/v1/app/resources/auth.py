from fastapi import APIRouter, HTTPException, status, Request, Depends
from pydantic import EmailStr, BaseModel
from typing import Any
from sqlalchemy.orm import Session
from ..managers.auth import AuthManager
from ..schemas.requests.user import UserRegister, SignInUser
from ...utils.logger import logger
from ...database.db import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["User Authentication"])


# Pydantic Model for email input (used in sign-in OTP endpoint)
class EmailInput(BaseModel):
    email: EmailStr


@router.post("/register", status_code=status.HTTP_201_CREATED, summary="Create a new user")
async def register(user_details: UserRegister, db: Session = Depends(get_db)) -> dict:
    try:
        logger.info("Creating a new user.")
        result = await AuthManager.register(user_details.model_dump(), db)
        logger.info("User created successfully.")
        return result
    except ValueError as e:
        logger.error(f"Error creating user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/login", status_code=status.HTTP_200_OK, summary="Sign in using email and password")
async def login(user_details: SignInUser) -> Any:
    try:
        logger.info("Signing in user with email and password.")
        return await AuthManager.login(user_details.model_dump())
    except ValueError as e:
        logger.error(f"Authentication failed: {str(e)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


@router.post("/reset_password", status_code=status.HTTP_200_OK, summary="Reset user password")
async def reset_password(email: EmailStr) -> Any:
    try:
        logger.info("Resetting password.")
        return await AuthManager.reset_password(email)
    except Exception as e:
        logger.error(f"Error resetting password: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/log_out")
async def sign_out():
    return await AuthManager.sign_out()

