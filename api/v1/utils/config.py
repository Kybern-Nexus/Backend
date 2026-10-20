#!/usr/bin/python3

import secrets
import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from pydantic import AnyHttpUrl
from typing import List

load_dotenv()

DB_PORT = os.getenv("DB_PORT")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")
REDIS_PASSWORD = os.getenv("REDIS_CLOUD_PASSWORD")
REDIS_HOST = os.getenv("REDIS_CLOUD_HOST")
PAYSTACK_SECRET_KEY= os.getenv("PAYSTACK_SECRET_KEY")
class Settings(BaseSettings):
    # DATABASE_URL: str = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?sslmode=require"
    DATABASE_URL: str = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    SECRET_KEY: str = os.getenv("SECRET_KEY", secrets.token_hex(32))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 30)
    REFRESH_TOKEN_EXPIRE_DAYS: int = os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 7)
    JWT_SECRET: str = os.getenv("JWT_SECRET", "")
    CORS_ORIGINS: List[AnyHttpUrl] = [
        "http://localhost",
        "http://localhost:3000",
        "http://127.0.0.1",
        "https://api.martsplaza.com"
    ]
    REDIS_HOST: str = REDIS_HOST or "localhost"
    REDIS_PASSWORD: str = REDIS_PASSWORD or ""
    REDIS_PORT: int = 6379
    REDIS_URL: str = ""
    PAYSTACK_SECRET_KEY: str = PAYSTACK_SECRET_KEY or ""
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    GOOGLE_REDIRECT_URI: str = os.getenv("GOOGLE_REDIRECT_URI", "")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:3000")
    
    # Cloudflare R2 Settings
    R2_ACCESS_KEY_ID: str = os.getenv("R2_ACCESS_KEY_ID", "")
    R2_SECRET_ACCESS_KEY: str = os.getenv("R2_SECRET_ACCESS_KEY", "")
    R2_ENDPOINT_URL: str = os.getenv("R2_ENDPOINT_URL", "")
    R2_BUCKET_NAME: dict = {
        "product": os.getenv("R2_BUCKET_NAME_PRODUCT"),
        "logo": os.getenv("R2_BUCKET_NAME_LOGO"),
        "profile": os.getenv("R2_BUCKET_NAME_PROFILE"),
    }
    R2_PUBLIC_URL_PREFIX: dict = {
        "product": os.getenv("R2_PUBLIC_URL_PRODUCT", ""),
        "logo": os.getenv("R2_PUBLIC_URL_LOGO", ""),
        "profile": os.getenv("R2_PUBLIC_URL_PROFILE", ""),
    }
    

    DEBUG: bool = False
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
