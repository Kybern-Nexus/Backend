#!/usr/bin/python3

from fastapi import FastAPI
from contextlib import asynccontextmanager
import uvicorn
from starlette.middleware.cors import CORSMiddleware
from api.v1.app.router.routers import api_router
from api.v1.utils.config import settings
from fastapi_limiter import FastAPILimiter

# from api.v1.utils.auth2 import AnonymousUserMiddleware
# from api.redis.redis_client import create_index

# Setup CORS origins
def _normalize_origins(origins):
    normalized = set()
    for o in origins or []:
        if isinstance(o, str):
            normalized.add(o.rstrip("/"))
            normalized.add(o.rstrip("/") + "/")
    fe_url = getattr(settings, "FRONTEND_URL", None)
    if fe_url and isinstance(fe_url, str):
        normalized.add(fe_url.rstrip("/"))
        normalized.add(fe_url.rstrip("/") + "/")
    return sorted(normalized)

ORIGINS = _normalize_origins(settings.CORS_ORIGINS)


from api.infrastructure.diagnostics import configure_logging, DiagnosticMiddleware
from api.infrastructure import telemetry

logger = configure_logging()

# Lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    telemetry.configure(settings)
    logger.info("service.starting", extra={"event": "service.starting"})
    from api.v1.app.cart.managers.cart_manager import response as redis_instance
    await redis_instance.ping()
    await FastAPILimiter.init(redis_instance)
    logger.info("service.ready", extra={"event": "service.ready"})
    try:
        yield
    finally:
        await FastAPILimiter.close()
        await redis_instance.connection_pool.disconnect()
        logger.info("service.stopping", extra={"event": "service.stopping"})
        telemetry.shutdown()


# Create FastAPI app
app = FastAPI(
    title="MartsPlaza Backend",
    lifespan=lifespan,
    debug=settings.DEBUG
)

# adding

app.include_router(api_router)



@app.get("/", include_in_schema=False)
async def index():
    return {
        "message": "Welcome to the MartsPlaza API."
    }


@app.get("/healthz", include_in_schema=False)
async def healthz():
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
async def readyz():
    from sqlalchemy import text
    from api.v1.database.db import SessionLocal

    checks = {"database": "error", "redis": "error"}
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"
    try:
        redis = FastAPILimiter.redis
        if redis is not None:
            await redis.ping()
            checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "error"
    ready = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "degraded", "checks": checks},
        headers={"Cache-Control": "no-store"},
    )


# Add CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# Add Logging Middleware
from api.infrastructure.identity.boundary import BrowserBoundary
app.add_middleware(BrowserBoundary)
app.add_middleware(DiagnosticMiddleware)

# add anonymous user middleware
# app.add_middleware(AnonymousUserMiddleware)


# Graceful Uvicorn Shutdown
def on_shutdown():
    logger.info("Gracefully shutting down Uvicorn.")




from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

@app.exception_handler(RequestValidationError)
async def safe_validation_error(request, exc):
    if request.url.path.startswith("/api/v1/catalog/merchant/"):
        from api.modules.catalog.schemas import friendly_validation
        return JSONResponse(status_code=422, content={"detail": friendly_validation(exc.errors())}, headers={"Cache-Control": "no-store, private"})
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(error["loc"]), "type": error["type"], "msg": error["msg"]}
        for error in exc.errors()]}, headers={"Cache-Control": "no-store, private"})

@app.exception_handler(SQLAlchemyError)
async def safe_database_error(request, exc):
    return JSONResponse(status_code=503,content={"detail":"Service temporarily unavailable"},
        headers={"Cache-Control":"no-store, private"})


if __name__ == "__main__":
    uvicorn.run("main:app", reload=True)
