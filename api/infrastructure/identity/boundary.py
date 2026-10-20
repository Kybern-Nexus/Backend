"""Browser mutations require CSRF; private responses cannot enter shared caches."""

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy.exc import SQLAlchemyError
from api.v1.database import db as database
from api.v1.utils.config import settings
from . import csrf


class BrowserBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        private = bool(
            request.headers.get("cookie")
            or request.headers.get("authorization")
            or request.url.path.startswith("/api/v1/auth/")
        )
        if request.method not in {"GET", "HEAD", "OPTIONS"} and private:

            def verify():
                with database.SessionLocal() as db:
                    csrf.validate(db, request.cookies, request.headers, settings)

            try:
                await run_in_threadpool(verify)
            except csrf.InvalidCSRF:
                return await JSONResponse(
                    {"detail": "Invalid request verification"},
                    403,
                    headers={"Cache-Control": "no-store, private"},
                )(scope, receive, send)
            except SQLAlchemyError:
                return await JSONResponse(
                    {"detail": "Authentication temporarily unavailable"},
                    503,
                    headers={"Cache-Control": "no-store, private"},
                )(scope, receive, send)

        async def guarded(message):
            if private and message["type"] == "http.response.start":
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in {b"cache-control", b"vary"}
                ]
                message = dict(
                    message,
                    headers=headers
                    + [
                        (b"cache-control", b"no-store, private"),
                        (b"vary", b"Cookie, Origin"),
                    ],
                )
            await send(message)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if (
                request.url.path.startswith("/api/v1/auth/")
                and message["type"] == "http.request"
            ):
                received += len(message.get("body", b""))
                if received > settings.AUTH_MAX_BODY_BYTES:
                    from fastapi import HTTPException

                    raise HTTPException(413, "Authentication request too large")
            return message

        await self.app(scope, limited_receive, guarded)
