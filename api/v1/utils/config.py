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
REDIS_CLOUD_PASSWORD = os.getenv("REDIS_CLOUD_PASSWORD")
REDIS_CLOUD_HOST = os.getenv("REDIS_CLOUD_HOST")
class Settings(BaseSettings):
    DATABASE_URL: str = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?sslmode=require"
    SECRET_KEY: str = os.getenv("SECRET_KEY", secrets.token_hex(32))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 30)
    JWT_SECRET: str = os.getenv("JWT_SECRET")

    # CORS_ORIGINS: List[AnyHttpUrl] = [
    #     "http://localhost",
    #     "http://localhost:3000",
    #     "http://127.0.0.1",
    #     "https://api.martsplaza.com"
    # ]

    # CORS_ORIGINS = [
    #     "http://localhost",
    #     "http://localhost:3000",
    #     "http://127.0.0.1",
    #     "https://api.martsplaza.com"
    # ]
    REDIS_HOST: str = REDIS_CLOUD_HOST
    REDIS_PASSWORD: str = REDIS_CLOUD_PASSWORD

    DEBUG: bool = False
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
