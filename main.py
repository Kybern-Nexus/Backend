#!/usr/bin/python3

import logging
from logging.handlers import RotatingFileHandler
from fastapi import FastAPI
from contextlib import asynccontextmanager
import uvicorn, os
from starlette.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from Backend.api.v1.app.router.routers import api_router
# from api.v1.app.router.routers import api_router


# Setup CORS origins
ORIGINS = [
    "http://localhost",
    "http://localhost:8000"
]

# Initialize logging
def configure_logging():
    # Create logger
    os.makedirs("logs", exist_ok=True)
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.setLevel(logging.ERROR)
    logger.setLevel(logging.WARNING)

    # Formatter
    formatter = logging.Formatter(
        '{"time": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s", "module": "%(module)s"}'
    )

    # File Handler for application logs
    app_log_handler = RotatingFileHandler("logs/app.log", maxBytes=5 * 1024 * 1024, backupCount=5)
    app_log_handler.setLevel(logging.INFO)
    app_log_handler.setLevel(logging.ERROR)
    app_log_handler.setLevel(logging.WARNING)
    app_log_handler.setFormatter(formatter)
    logger.addHandler(app_log_handler)

    # File Handler for audit logs
    audit_log_handler = RotatingFileHandler("logs/audit.log", maxBytes=5 * 1024 * 1024, backupCount=5)
    audit_log_handler.setLevel(logging.INFO)
    audit_log_handler.setFormatter(formatter)
    audit_logger = logging.getLogger("audit")
    audit_logger.setLevel(logging.INFO)
    audit_logger.addHandler(audit_log_handler)

    return logger

# Configure the logger
logger = configure_logging()

# Lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("MartPlaza Backend is starting up.")
    yield
    logger.info("MartPlaza Backend is shutting down.")

# Create FastAPI app
app = FastAPI(title="MartPlaza Backend", lifespan=lifespan)
app.include_router(api_router)

# Instrument FastAPI
Instrumentator().instrument(app).expose(app)

@app.get("/")
async def index():
    return {
        "message": "MartPlaza, is a work in progress, give us some time."
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

if __name__ == "__main__":
    uvicorn.run("main:app", reload=True)
