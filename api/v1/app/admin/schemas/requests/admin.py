from pydantic import BaseModel, EmailStr
from typing import Optional
from ...models.enums import AdminType


class AdminRegister(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    password: str
    photo_url: Optional[str] = None
    role: AdminType = AdminType.regular_admin
    phone: str
    location: str


class AdminSignIn(BaseModel):
    email: EmailStr
    password: str


class AdminUpdateProfile(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    role: Optional[AdminType] = None
    location: Optional[str] = None
