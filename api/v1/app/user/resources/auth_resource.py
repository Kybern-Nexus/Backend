"""authentication resource module."""

from fastapi import APIRouter, HTTPException, status, Depends, Request
from pydantic import BaseModel
from typing import Any
from sqlalchemy.orm import Session
from api.v1.app.user.managers.auth_manager import AuthManager
from api.v1.app.user.schemas.requests.user import (
    UserRegister,
    SignInUser,
    VerifyEmail,
    PasswordResetEmail,
    PasswordUpdate,
    PasswordSetup,
    SelectRoleRequest,
)
from api.v1.utils.logger import logger
from api.v1.database.db import get_db
from fastapi.responses import RedirectResponse
from api.v1.app.user.models.authentication_model import EmailInput
from fastapi_limiter.depends import RateLimiter
from api.v1.utils.config import settings
from google_auth_oauthlib.flow import Flow
import google.oauth2.id_token
from google.auth.transport import requests
from api.v1.utils.auth import get_current_user
import os

# Allow insecure transport for local development (HTTP)
if settings.ENVIRONMENT == "development":
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

router = APIRouter(prefix="/api/v1/auth", tags=["User Authentication"])

ALLOWED_PROVIDERS = ["google", "facebook"]

# Store state tokens temporarily (in production, use Redis or database)
oauth_states = {}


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
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Sign in using email and password",
    dependencies=[Depends(RateLimiter(times=5, minutes=1))],
)
async def login(user_details: SignInUser, db: Session = Depends(get_db)) -> Any:
    try:
        logger.info("Signing in user with email and password.")
        return await AuthManager.login(user_details.model_dump(), db)
    except ValueError as e:
        logger.error(f"Authentication failed: {str(e)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


client_config = {
    "web": {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET.get_secret_value(),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "userinfo_uri": "https://www.googleapis.com/oauth2/v3/userinfo",
        "redirect_uris": [settings.GOOGLE_REDIRECT_URI]
    }
}

def get_google_flow():
    """Create a new Google OAuth flow for each request."""
    return Flow.from_client_config(
        client_config=client_config,
        scopes=["openid", "https://www.googleapis.com/auth/userinfo.email", "https://www.googleapis.com/auth/userinfo.profile"],
        redirect_uri=settings.GOOGLE_REDIRECT_URI
    )

# Keep a global flow reference for login endpoint
flow = get_google_flow()


@router.get("/google/login")
async def google_login():
    """Initiate Google OAuth flow."""
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true"
    )
    # Store the state for validation in callback
    oauth_states[state] = True
    logger.info(f"Google login initiated with state: {state}")
    return RedirectResponse(authorization_url)


@router.get("/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    """Handle Google OAuth callback."""
    try:
        # Extract state from request
        state = request.query_params.get("state")
        if not state:
            logger.warning("Google callback received without state parameter")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing state parameter")
        
        # Validate state for CSRF protection
        if state not in oauth_states:
            logger.warning(f"Invalid state received in Google callback: {state}")
            logger.warning(f"Available states: {list(oauth_states.keys())}")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid state parameter")
        
        # Remove state after validation (one-time use)
        del oauth_states[state]
        logger.info("State validation passed")
        
        # Create a fresh flow for this callback (important!)
        callback_flow = get_google_flow()
        
        # Fetch and validate token
        try:
            callback_flow.fetch_token(authorization_response=str(request.url))
            logger.info("Token fetched successfully")
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to fetch token: {str(e)}")
        
        credentials = callback_flow.credentials
        logger.info(f"Credentials type: {type(credentials)}, has id_token: {hasattr(credentials, 'id_token')}")
        
        if not credentials or not credentials.id_token:
            logger.error("No credentials or id_token received from Google")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to authenticate with Google")
        
        # Verify the ID token
        try:
            id_info = google.oauth2.id_token.verify_oauth2_token(
                id_token=credentials.id_token,
                request=requests.Request(),
                audience=settings.GOOGLE_CLIENT_ID
            )
            logger.info(f"ID token verified successfully")
        except Exception as e:
            logger.error(f"Error verifying ID token: {str(e)}", exc_info=True)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to verify token: {str(e)}")

        email = id_info.get("email")
        full_name = id_info.get("name")

        if not email:
            logger.error("No email found in Google ID token")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve email from Google")

        user, tokens = await AuthManager.login_or_create_google_user(email, full_name, db)
        
        # Redirect to frontend with tokens
        frontend_url = settings.FRONTEND_URL or "http://localhost:3000"
        redirect_url = f"{frontend_url}/callback?access_token={tokens['access_token']}&refresh_token={tokens['refresh_token']}&token_type={tokens['token_type']}"
        
        logger.info(f"Google authentication successful for user: {email}")
        return RedirectResponse(url=redirect_url)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in Google callback: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Google authentication failed")

@router.post(
    "/resend_verification_email",
    status_code=status.HTTP_200_OK,
    summary="Resend verification email",
    dependencies=[Depends(RateLimiter(times=5, minutes=1))],
)
async def resend_verification_email(user_data: EmailInput, db: Session = Depends(get_db)) -> Any:
    try:
        logger.info("Resending verification email.")
        return await AuthManager.resend_verification_email(user_data.model_dump(), db)
    except ValueError as e:
        logger.error(f"Error resending verification email: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/verify_email", status_code=status.HTTP_200_OK, summary="Verify user email")
async def verify_email(verification_data: VerifyEmail, db: Session = Depends(get_db)) -> dict:
    return await AuthManager.verify_email(verification_data.token, db)


@router.get("/verify_email", status_code=status.HTTP_200_OK, summary="Verify user email via link")
async def verify_email_link(token: str, db: Session = Depends(get_db)) -> dict:
    """Verify user email from a link (GET request with token as query parameter)."""
    return await AuthManager.verify_email(token, db)


@router.post(
    "/forgot_password",
    status_code=status.HTTP_200_OK,
    summary="Forgot password",
    dependencies=[Depends(RateLimiter(times=5, minutes=1))],
)
async def forgot_password(user_data: PasswordResetEmail, db: Session = Depends(get_db)) -> dict:
    return await AuthManager.forgot_password(user_data.model_dump(), db)


@router.post("/password/resend_forgot_password", status_code=status.HTTP_200_OK, summary="Resend forgot password email")
async def resend_forgot_password_email(user_data: PasswordResetEmail, db: Session = Depends(get_db)) -> dict:
    return await AuthManager.resend_forgot_password_email(user_data.model_dump(), db)


@router.post("/reset_password", status_code=status.HTTP_200_OK, summary="Reset password")
async def reset_password(password_data: PasswordUpdate, db: Session = Depends(get_db)) -> dict:
    return await AuthManager.reset_password(password_data.token, password_data.hashed_password, db)


@router.post("/role/select", status_code=status.HTTP_200_OK, summary="Select user role")
async def select_role(
    data: SelectRoleRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """Select a role for the logged-in user (extracted from JWT)."""
    user_id = current_user.id
    return await AuthManager.select_role(user_id=user_id, role=data.role, db=db)


@router.post("/role/upgrade", status_code=status.HTTP_200_OK, summary="Upgrade user role")
async def upgrade_role(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
) -> dict:
    """Upgrade the logged-in user's role to MERCHANT."""
    return await AuthManager.upgrade_role(current_user.id, db)


@router.post("/password/setup", status_code=status.HTTP_200_OK, summary="Setup password for social users")
async def setup_password(
    password_data: PasswordSetup,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
) -> dict:
    """Allow Google/Social users to set their first password."""
    return await AuthManager.setup_password(current_user.id, password_data, db)


@router.get("/log_out")
async def sign_out():
    return await AuthManager.sign_out()

