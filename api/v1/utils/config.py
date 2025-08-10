#!/usr/bin/python3

import secrets
import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from pydantic import AnyHttpUrl
from typing import List, Optional

load_dotenv()

# Get environment variables with defaults for testing
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "test_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "test_password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_NAME = os.getenv("DB_NAME", "test_db")
REDIS_PASSWORD = os.getenv("REDIS_CLOUD_PASSWORD", "test_redis_password")
REDIS_HOST = os.getenv("REDIS_CLOUD_HOST", "localhost")
PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY", "test_paystack_key")

class Settings(BaseSettings):
    # Use SQLite for testing or PostgreSQL for production
    DATABASE_URL: str = (
        os.getenv("DATABASE_URL", "sqlite:///./test.db") 
        if os.getenv("TEST_MODE") == "true" 
        else f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?sslmode=require"
    )
    SECRET_KEY: str = os.getenv("SECRET_KEY", secrets.token_hex(32))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    JWT_SECRET: str = os.getenv("JWT_SECRET", "test-jwt-secret-key-for-testing-only")
    CORS_ORIGINS: List[AnyHttpUrl] = [
        "http://localhost",
        "http://localhost:3000", 
        "http://127.0.0.1",
        "https://api.martsplaza.com"
    ]
    REDIS_HOST: str = REDIS_HOST
    REDIS_PASSWORD: str = REDIS_PASSWORD
    PAYSTACK_SECRET_KEY: str = PAYSTACK_SECRET_KEY
    
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"
    
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
