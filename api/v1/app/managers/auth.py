import logging
import os
from dotenv import load_dotenv
from fastapi import HTTPException, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from ...utils.logger import logger
from ....supabase.supabase_client import supabase
import secrets

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class AuthManager:
    @staticmethod
    async def _handle_request(method_name, *args, **kwargs):
        """
        Helper method to handle Supabase Auth requests.
        """
        try:
            method = getattr(supabase.auth, method_name)
            response = method(*args, **kwargs)

            # Convert response to dictionary for JSON serialization
            if hasattr(response, "user") or hasattr(response, "session"):
                response_dict = {
                    "user": response.user.__dict__ if response.user else None,
                    "session": response.session.__dict__ if response.session else None
                }
                logger.info(f"AuthManager.{method_name} successful.")
                return response_dict

            # If response is already a dict or primitive, return as is
            return response

        except Exception as e:
            logger.error(f"AuthManager.{method_name} failed: {str(e)}")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    @staticmethod
    async def register(user_data: dict, db: Session) -> dict:
        """
        Creates a new user in Supabase Auth.
        """
        try:
            existing_user =  supabase.table("users").select("*").eq("email", user_data["email"]).execute()
            if existing_user.data:
                logger.warning(f"User with email {user_data['email']} already exists.")
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User with this email already exists.")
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
        except Exception as e:
            logger.error(f"Error creating user: {str(e)}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    @staticmethod
    async def resend_verification_email(user_data: dict) -> dict:
        """
        Resends the verification email to the user.
        """
        try:
            response = supabase.auth.resend(
                {
                    "type": "signup",
                    "email": user_data["email"],
                    "options": {
                        "email_redirect_to": "https://martsplaza-frontend.onrender.com/verifysuccessful"
                    }
                }
            )
            if response.error:
                print(f"Error resending confirmation email: {response.error}")
            else:
                print("Confirmation email resent successfully!")
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
            
    @staticmethod
    async def login(user_data: dict) -> dict:
        """
        Signs in a user with email and password.
        """
        return await AuthManager._handle_request("sign_in_with_password", {
            "email": user_data["email"],
            "password": user_data["hashed_password"]
        })

    @staticmethod
    async def sign_out():
        """
        this logs out user
        :return:
        """
        return supabase.auth.sign_out()


    @staticmethod
    def social_auth_login(provider: str):
        """
        Initiates social login with the specified provider.
        """
        if provider not in ["google", "facebook"]:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid provider")

        # Generate a random state parameter for CSRF protection
        state = secrets.token_urlsafe(16)

        # Initialize social auth with Supabase
        auth_response = supabase.auth.sign_in_with_oauth({
            "provider": provider,
            "options": {
                "redirect_to": f"https://martsplaza-frontend.onrender.com/auth/callback?state={state}",
                "scopes": "email profile",
                "query_params": {
                    "state": state,
                    "access_type": "offline",
                    "prompt": "consent"
                }
            }
        })

        if not auth_response.url:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to initialize social authentication")

        logger.info(f"Initiating {provider} authentication")
        return auth_response.url, state
    

    @staticmethod
    def get_user_from_token(access_token: str) -> dict:
        """
        Retrieves user information from the access token.
        """
        try:
            user = supabase.auth.get_user(access_token)
            if not user or not user.user:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
            return {
                "id": user.user.id,
                "email": user.user.email,
                "phone": user.user.phone,
                "first_name": user.user.user_metadata.get("first_name"),
                "last_name": user.user.user_metadata.get("last_name"),
                "role": user.user.user_metadata.get("role", "buyer")
            }
        except Exception as e:
            logger.error(f"Error retrieving user from token: {str(e)}")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

