"""authentication manager module."""

import logging
from dotenv import load_dotenv
from fastapi import HTTPException, status
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature
from api.v1.utils.passwords import pwd_context
from dotenv import load_dotenv
from api.v1.app.enums.enums import RoleType
from sqlalchemy.orm import Session
from api.v1.utils.decorators import service_handler
from api.v1.app.user.models.user_model import User 
from api.v1.utils.jwt_handler import create_access_token, create_refresh_token
import os
from api.v1.utils.email_sender import send_email
from api.v1.app.enums.enums import AuthProvider

FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")
load_dotenv()
SECRET_KEY = os.environ.get("SECRET_KEY")

s = URLSafeTimedSerializer(SECRET_KEY)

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
        try:
            hashed_password = pwd_context.hash(user_data["password"])
            new_user = User(
                email=user_data["email"],
                hashed_password=hashed_password,
                first_name=user_data.get("first_name"),
                last_name=user_data.get("last_name"),
                phone=user_data.get("phone"),
            )
            db.add(new_user)
            db.commit()
            db.refresh(new_user)

            token = s.dumps(new_user.email, salt='email-confirm')
            verification_link = f"{FRONTEND_URL}/verify-successful?token={token}"
            greeting = f"Hi {new_user.first_name}," if new_user.first_name else "Hi there,"
            await send_email(
                to_email=new_user.email,
                subject="Welcome to MartsPlaza! Please verify your email address.",
                body=(
                    f"{greeting}\n\n"
                    "Thanks for signing up with MartsPlaza.\n\n"
                    "Before you can start exploring the best deals and offers, we just need to make sure this email belongs to you.\n\n"
                    "Click the button below to verify your email address:\n\n"
                    f"{verification_link}\n\n"
                    "If you didn't create an account with us, no worries—you can safely ignore this email."
                ),
                cta_url=verification_link,
                cta_label="Click here to verify email",
            )

        except Exception as e:
            logger.error(f"Error in register: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
            )

        return {
            "message": "User created successfully. Please check your email to verify your account.",
            "user_data": {
                "id": new_user.id,
                "email": new_user.email,
                "first_name": new_user.first_name,
                "last_name": new_user.last_name,
                "phone": new_user.phone,
            },
        }

    @staticmethod
    @service_handler("Login user")
    async def login(user_data: dict, db: Session) -> dict:
        """login."""
        user = db.query(User).filter(User.email == user_data["email"]).first()

        if not user or not pwd_context.verify(
            user_data["password"], user.hashed_password
        ):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        if not user.email_verified:
            raise HTTPException(status_code=401, detail="Please verify your email before logging in.")

        if not user.is_active:
            raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")

        access_token = create_access_token(data={"sub": str(user.id), "role": user.role, "email": user.email})
        refresh_token = create_refresh_token(data={"sub": str(user.id), "role": user.role, "email": user.email})
        return {
            "message": "User logged in successfully",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user_data": {
                "id": user.id,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "role": user.role,
            },
        }

    @staticmethod
    @service_handler("Login or create Google user")
    async def login_or_create_google_user(email: str, full_name: str, db: Session) -> tuple[dict, dict]:
        """Login or create a user with Google OAuth."""
        user = db.query(User).filter(User.email == email).first()

        if not user:
            # Create a new user
            first_name, last_name = full_name.split(" ", 1) if " " in full_name else (full_name, "")
            new_user = User(
                email=email,
                first_name=first_name,
                last_name=last_name,
                auth_provider=AuthProvider.GOOGLE,
                email_verified=True,
                role=RoleType.UNSET
            )
            db.add(new_user)
            db.commit()
            db.refresh(new_user)
            user = new_user

        access_token = create_access_token(data={"sub": str(user.id)})
        refresh_token = create_refresh_token(data={"sub": str(user.id)})
        
        return {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role.name if user.role else None
        }, {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer"
        }

    @staticmethod
    @service_handler("Verify email")
    async def verify_email(token: str, db: Session) -> dict:
        """Verify user email."""
        try:
            email = s.loads(token, salt='email-confirm', max_age=3600)

            user = db.query(User).filter(User.email == email).first()
            if not user:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

            # ✅ Idempotent verification
            if user.email_verified:
                access_token = create_access_token({"sub": str(user.id)})
                return {
                    "message": "Email already verified",
                    "access_token": access_token,
                    "email_verified": True
                }

            # Mark user as verified
            user.email_verified = True
            db.commit()
            db.refresh(user)

            access_token = create_access_token({"sub": str(user.id)})
            return {
                "message": "Email verified successfully",
                "access_token": access_token,
                "email_verified": True
            }

        except SignatureExpired:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Verification link expired"
            )
        except BadSignature:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification token"
            )
        except Exception as e:
            logger.error(f"Error verifying email: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired token"
            )

    @staticmethod
    @service_handler("Resend verification email")
    async def resend_verification_email(user_data: dict, db: Session) -> dict:
        """Resend verification email."""
        user = db.query(User).filter(User.email == user_data["email"]).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        if user.email_verified:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already verified.")

        try:
            token = s.dumps(user.email, salt='email-confirm')
            verification_link = f"{FRONTEND_URL}/verify-successful?token={token}"
            await send_email(
                to_email=user.email,
                subject="Verify your email address",
                body=f"Please click the following link to verify your email address: {verification_link}"
            )
            return {"message": "Verification email resent successfully."}
        except Exception as e:
            logger.error(f"Error resending verification email: {str(e)}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    @staticmethod
    @service_handler("Reset password")
    async def reset_password(token: str, password: str, db: Session) -> dict:
        """Reset password."""
        try:
            email = s.loads(token, salt='password-reset', max_age=3600)
        except Exception:
            raise HTTPException(status_code=400, detail="The password reset link is invalid or has expired.")

        user = db.query(User).filter(User.email == email).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        user.hashed_password = pwd_context.hash(password)
        db.commit()

        return {"message": "Password reset successfully."}

    @staticmethod
    @service_handler("Resend forgot password email")
    async def resend_forgot_password_email(user_data: dict, db: Session) -> dict:
        """Resend forgot password email."""
        user = db.query(User).filter(User.email == user_data["email"]).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        token = s.dumps(user.email, salt='password-reset')
        reset_link = f"{FRONTEND_URL}/reset-password?token={token}"
        await send_email(
            to_email=user.email,
            subject="Reset your MartsPlaza password",
            body=(
                "We received a request to reset the password for your MartsPlaza account.\n\n"
                "Click the button below to choose a new password. For your security, this link expires in 1 hour.\n\n"
                "If you didn't request a password reset, you can safely ignore this email—your current password will remain unchanged."
            ),
            cta_url=reset_link,
            cta_label="Reset your password",
            footer_reason="You're receiving this email because a password reset was requested for your MartsPlaza account.",
        )

        return {"message": "If the email exists in our system, a password reset link will be sent."}

    @staticmethod
    @service_handler("Forgot password")
    async def forgot_password(user_data: dict, db: Session) -> dict:
        """Send forgot password email."""
        user = db.query(User).filter(User.email == user_data["email"]).first()
        if not user:
            # Don't reveal if email exists for security
            return {"message": "If the email exists in our system, a password reset link will be sent."}

        token = s.dumps(user.email, salt='password-reset')
        reset_link = f"{FRONTEND_URL}/reset-password?token={token}"
        await send_email(
            to_email=user.email,
            subject="Reset your MartsPlaza password",
            body=(
                "We received a request to reset the password for your MartsPlaza account.\n\n"
                "Click the button below to choose a new password. For your security, this link expires in 1 hour.\n\n"
                "If you didn't request a password reset, you can safely ignore this email—your current password will remain unchanged."
            ),
            cta_url=reset_link,
            cta_label="Reset your password",
            footer_reason="You're receiving this email because a password reset was requested for your MartsPlaza account.",
        )

        return {"message": "If the email exists in our system, a password reset link will be sent."}

    @staticmethod
    @service_handler("Sign out")
    async def sign_out() -> dict:
        """Sign out user."""
        return {"message": "User signed out successfully."}

    @staticmethod
    @service_handler("Select role")
    async def select_role(user_id: str, role: str, db: Session) -> dict:
        """Select role."""
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        if user.role != RoleType.UNSET:
            raise HTTPException(status_code=400, detail="Role has already been set.")

        if role not in [RoleType.BUYER, RoleType.MERCHANT]:
            raise HTTPException(status_code=400, detail="Invalid role.")

        user.role = role
        db.commit()

        return {"message": f"Role {role} selected successfully."}

    @staticmethod
    @service_handler("Upgrade role")
    async def upgrade_role(user_id: str, db: Session) -> dict:
        """Upgrade role to MERCHANT."""
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        if user.role == RoleType.MERCHANT:
            raise HTTPException(status_code=400, detail="User is already a merchant.")

        user.role = RoleType.MERCHANT
        db.commit()

        return {"message": "User upgraded to merchant successfully."}

    @staticmethod
    @service_handler("Setup password")
    async def setup_password(user_id: str, password_data: any, db: Session) -> dict:
        """Set a password for a user who doesn't have one (e.g., Google user)."""
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        if user.hashed_password:
            raise HTTPException(status_code=400, detail="Password already set. Please use password change/reset instead.")

        user.hashed_password = pwd_context.hash(password_data.hashed_password)
        db.commit()

        return {"message": "Password set up successfully."}
