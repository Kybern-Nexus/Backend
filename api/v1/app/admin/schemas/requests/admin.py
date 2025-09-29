#!/usr/bin/python3


from pydantic import BaseModel, EmailStr

from api.v1.app.enums.enums import RoleType


class AdminRegister(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    password: str
    photo_url: str = None
    role: str = None
    phone: str
    location: str


class AdminSignIn(BaseModel):
    email: EmailStr
    password: str


class AdminUpdateProfile(BaseModel):
    first_name: str = None
    last_name: str = None
    email: EmailStr = None
    phone: str = None
    role: RoleType = None
    location: str = None
