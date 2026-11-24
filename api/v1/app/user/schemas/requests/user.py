#!/usr/bin/python3

from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from string import punctuation
from api.v1.app.enums.enums import RoleType


# Shared Password Validator
def validate_password(hashed_password: str) -> str:
    """Validates password strength."""
    if not any(c.isupper() for c in hashed_password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not any(c.islower() for c in hashed_password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not any(c.isdigit() for c in hashed_password):
        raise ValueError("Password must contain at least one digit.")
    if not any(c in punctuation for c in hashed_password):
        raise ValueError("Password must contain at least one special character.")
    return hashed_password


# User Registration Schema
class UserRegister(BaseModel):
    email: EmailStr = Field(..., description="User's email address.")
    password: str = Field(
        ..., min_length=8, max_length=128, description="Password must be strong."
    )
    first_name: str = Field(..., description="User's first name.")
    last_name: str = Field(..., description="User's last name.")
    phone: Optional[str] = Field(None, description="User's phone number.")

    @field_validator("password")
    def validate_password_strength(cls, value):
        return validate_password(value)


# Update User Schema
class UpdateUser(BaseModel):
    # email: Optional[EmailStr] = Field(None, description="User's updated email address.")
    first_name: Optional[str] = Field(None, description="User's updated first name.")
    last_name: Optional[str] = Field(None, description="User's updated last name.")
    photo_url: Optional[str] = Field(None, description="Updated photo URL.")
    phone: Optional[str] = Field(None, description="Updated phone number.")
    # class Config:
    #     from_attributes = True


# Sign In Schema
class SignInUser(BaseModel):
    email: EmailStr = Field(..., description="User's email for sign-in.")
    password: str = Field(..., min_length=1, max_length=128, description="User's password for sign-in.")


class PasswordResetEmail(BaseModel):
    email: EmailStr = Field(..., description="User's email for password reset.")


class PasswordUpdate(BaseModel):
    token: str = Field(..., description="Reset token.")
    hashed_password: str = Field(..., description="User's new password.")
    confirm_password: str = Field(..., description="Confirmation of the new password.")

    @model_validator(mode='after')
    def check_passwords_match(self) -> 'PasswordUpdate':
        if self.hashed_password != self.confirm_password:
            raise ValueError('Passwords do not match')
        return self


class PasswordSetup(BaseModel):
    hashed_password: str = Field(
        ..., min_length=8, max_length=128, description="User's new password."
    )
    confirm_password: str = Field(..., description="Confirmation of the new password.")

    @field_validator("hashed_password")
    def validate_password_strength(cls, value):
        return validate_password(value)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "PasswordSetup":
        if self.hashed_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class VerifyEmail(BaseModel):
    token: str

class SelectRoleRequest(BaseModel):
    role: str = Field(..., description="Role to select (e.g. 'BUYER' or 'MERCHANT')")


