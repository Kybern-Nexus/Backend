from fastapi import APIRouter, HTTPException, status
from fastapi.responses import RedirectResponse
from typing import Optional
import secrets
from api.supabase.supabase_client import supabase
from ...utils.logger import logger


router = APIRouter(prefix="/api/v1/auth", tags=["Social Authentication"])

ALLOWED_PROVIDERS = ["google", "facebook"]
FRONTEND_CALLBACK_URL = "http://localhost:3000/auth/callback"  

@router.get("/login/{provider}")
async def social_login(provider: str):
    """Initiate scocial login with the specified provider."""
    if provider not in ALLOWED_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid provider. Allowed providers are: {', '.join(ALLOWED_PROVIDERS)}"
        )

    try:
        # Generate state parameter for security
        state = secrets.token_urlsafe(32)
        
        # Initialize social auth with Supabase
        auth_response = supabase.auth.sign_in_with_oauth({
            "provider": provider,
            "options": {
                "redirect_to": FRONTEND_CALLBACK_URL,
                "scopes": "email profile",
                "query_params": {
                    "state": state,
                    "access_type": "offline",
                    "prompt": "consent"
                }
            }
        })

        if not auth_response.url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to initialize social authentication"
            )

        logger.info(f"Initiating {provider} authentication")
        return RedirectResponse(url=auth_response.url)

    except Exception as e:
        logger.error(f"Error initiating social auth: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/callback")
async def auth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None
):
    """Handles the OAuth callback from social providers."""
    if error or error_description:
        logger.error(f"OAuth error: {error}, Description: {error_description}")
        return RedirectResponse(
            url=f"{FRONTEND_CALLBACK_URL}?error={error}&error_description={error_description}"
        )

    try:
        # Exchange the code for a session
        session = supabase.auth.exchange_code_for_session(code)
        
        if not session or not session.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Failed to authenticate user"
            )

        # Construct user data
        user_data = {
            "id": session.user.id,
            "email": session.user.email,
            "full_name": session.user.user_metadata.get("full_name"),
            "avatar_url": session.user.user_metadata.get("avatar_url")
        }

        # Success redirect with token
        return RedirectResponse(
            user_data,
            url=f"{FRONTEND_CALLBACK_URL}?access_token={session.session.access_token}"
            f"&refresh_token={session.session.refresh_token}"
            f"&provider={session.user.app_metadata.get('provider', 'unknown')}"
        )

    except Exception as e:
        logger.error(f"Error in auth callback: {str(e)}")
        return RedirectResponse(
            url=f"{FRONTEND_CALLBACK_URL}?error=authentication_failed&error_description={str(e)}"
        )
