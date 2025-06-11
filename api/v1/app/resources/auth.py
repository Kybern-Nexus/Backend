from fastapi import APIRouter, HTTPException, status, Request, Depends
from pydantic import EmailStr, BaseModel
from typing import Any
from sqlalchemy.orm import Session
from ..managers.auth import AuthManager
from ..schemas.requests.user import UserRegister, SignInUser
from ...utils.logger import logger
from ...database.db import get_db
from fastapi.responses import RedirectResponse, JSONResponse

router = APIRouter(prefix="/api/v1/auth", tags=["User Authentication"])

ALLOWED_PROVIDERS = ["google", "facebook"]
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

@router.post("/resend_verification_email", status_code=status.HTTP_200_OK, summary="Resend verification email")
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

@router.get("/login/{provider}", status_code=status.HTTP_302_FOUND, summary="Social login")
async def social_login(provider: str):
    """initiate social login with the specified provider."""

    if provider not in ALLOWED_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid provider. Allowed providers are: {', '.join(ALLOWED_PROVIDERS)}"
        )
    try:
        url, state = AuthManager.social_auth_login(provider)
        response = RedirectResponse(url=url)
        response.set_cookie("oauth_state", state, httponly=True, secure=True, samesite="Lax", max_age=600)
        return response
    except Exception as e:
        logger.error(f"Error initiating social auth: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

class TokenData(BaseModel):
    access_token: str
    state: str
@router.post("/verify_token", status_code=status.HTTP_200_OK, summary="Verify social auth token")
async def verify_token(token_data: TokenData, request: Request):
    """
    Verify the social auth token and return user data.
    """
    stored_state = request.cookies.get("oauth_state")
    if not stored_state or token_data.state != stored_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or missing state parameter (possible CSRF attempt)"
        )
    try:
        access_token = token_data.access_token
        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Access token is required"
            )
        user = AuthManager.get_user_from_token(access_token)
        response = JSONResponse(content={"message": "Token verified successfully", "user_data": user})
        response.delete_cookie("oauth_state")
        return response
    except ValueError as e:
        logger.error(f"Error verifying social auth token: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error during token verification: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))