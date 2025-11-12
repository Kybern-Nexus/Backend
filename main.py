#!/usr/bin/python3

import logging
from logging.handlers import RotatingFileHandler
from fastapi import FastAPI
from contextlib import asynccontextmanager
import uvicorn, os
from starlette.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.middleware.base import BaseHTTPMiddleware
import signal
from api.v1.app.router.routers import api_router
from api.v1.utils.config import settings
from fastapi_limiter import FastAPILimiter
import redis.asyncio as redis

# from api.v1.utils.auth2 import AnonymousUserMiddleware
# from api.redis.redis_client import create_index

# Setup CORS origins
# ORIGINS = settings.CORS_ORIGINS if settings.CORS_ORIGINS else [
#     "http://localhost",
#     "http://localhost:8000",
#     "http://localhost:3000"
# ]

ORIGINS = [
    "http://localhost",
    "http://localhost:8000",
    "http://localhost:3000",
    "https://api.martplaza.com",
    "https://martsplaza-frontend.onrender.com",
    "https://martsplaza.com",
    "https://www.martplaza.com",
    "https://app.martsplaza.com"
]


# Initialize logging
def configure_logging():
    os.makedirs("logs", exist_ok=True)
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Formatter
    formatter = logging.Formatter(
        '{"time": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s", "module": "%(module)s"}'
    )

    # File Handler for application logs
    app_log_handler = RotatingFileHandler("logs/app.log", maxBytes=5 * 1024 * 1024, backupCount=5)
    app_log_handler.setLevel(logging.INFO)
    app_log_handler.setFormatter(formatter)
    logger.addHandler(app_log_handler)

    # File Handler for audit logs
    audit_log_handler = RotatingFileHandler("logs/audit.log", maxBytes=5 * 1024 * 1024, backupCount=5)
    audit_log_handler.setLevel(logging.INFO)
    audit_log_handler.setFormatter(formatter)
    audit_logger = logging.getLogger("audit")
    audit_logger.addHandler(audit_log_handler)

    return logger


# Configure the logger
logger = configure_logging()

# this func create an index for redis add it should be called once
# create_index()

# Lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("MartPlaza Backend is starting up.")
    try:
        if settings.REDIS_HOST and settings.REDIS_PASSWORD:
            # Construct Redis URL with authentication
            redis_url = f"redis://default:{settings.REDIS_PASSWORD}@{settings.REDIS_HOST}"
            redis_instance = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)
            await FastAPILimiter.init(redis_instance)
            logger.info("Redis connection initialized successfully.")
        else:
            logger.warning("Redis not configured. Rate limiting will be disabled.")
    except Exception as e:
        logger.error(f"Failed to connect to Redis: {e}. Rate limiting will be disabled.")
    yield
    logger.info("MartPlaza Backend is shutting down.")


# Middleware for logging requests and responses
class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        try:
            logger.info(f"Request: {request.method} {request.url}")
            response = await call_next(request)
            logger.info(f"Response status: {response.status_code}")
            return response
        except Exception as e:
            logger.exception(f"Unhandled exception during request: {request.method} {request.url}")
            raise e



# Create FastAPI app
app = FastAPI(
    title="MartPlaza Backend",
    lifespan=lifespan,
    debug=settings.DEBUG
)

# adding

app.include_router(api_router)

# Instrument FastAPI
Instrumentator().instrument(app).expose(app)


@app.get("/", include_in_schema=False)
async def index():
    return {
        "message": "Welcome to the MartPlaza API."
    }


# Add CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# Add Logging Middleware
app.add_middleware(LoggingMiddleware)

# add anonymous user middleware
# app.add_middleware(AnonymousUserMiddleware)


# Graceful Uvicorn Shutdown
def on_shutdown():
    logger.info("Gracefully shutting down Uvicorn.")


if __name__ == "__main__":
    uvicorn.run("main:app", reload=True)
