"""Browser mutations require CSRF; private responses cannot enter shared caches."""

import re

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.v1.database import db as database
from api.v1.utils.config import settings

from . import csrf
from .transport import bearer_token
from fastapi import HTTPException


class BrowserBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        mobile_auth = request.url.path.startswith("/api/v1/mobile/auth/")
        rider_link = request.url.path.startswith("/api/v1/shipping/rider/")
        # Only these anonymous, token-in-body native endpoints need no browser
        # challenge. Other Bearer mutations must authenticate before exemption.
        anonymous_native_auth = not request.cookies and request.url.path in {
            "/api/v1/mobile/auth/" + path
            for path in (
                "login",
                "google",
                "refresh",
                "register",
                "resend-verification",
                "verify-email",
                "forgot-password",
                "reset-password",
            )
        }
        private = bool(
            request.headers.get("cookie")
            or request.headers.get("authorization")
            or request.url.path.startswith("/api/v1/auth/")
            or mobile_auth
            or rider_link
        )
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and private
            and not anonymous_native_auth
            and not rider_link
        ):

            def verify():
                with database.SessionLocal() as db:
                    from api.modules.admin.auth import (
                        admin_cookie_name,
                        validate_admin_csrf,
                    )

                    if bearer_token(request) is not None:
                        from .http import check_csrf

                        check_csrf(request, db)
                    elif request.cookies.get(
                        admin_cookie_name()
                    ) and request.url.path.startswith(
                        ("/api/v1/admin", "/api/v1/support")
                    ):
                        validate_admin_csrf(
                            db,
                            request.cookies,
                            request.headers,
                            allow_anonymous=request.url.path
                            == "/api/v1/admin/auth/login",
                        )
                    else:
                        csrf.validate(db, request.cookies, request.headers, settings)

            try:
                await run_in_threadpool(verify)
            except csrf.InvalidCSRF:
                return await JSONResponse(
                    {"detail": "Invalid request verification"},
                    403,
                    headers={"Cache-Control": "no-store, private"},
                )(scope, receive, send)
            except HTTPException as exc:
                return await JSONResponse(
                    {"detail": exc.detail}, exc.status_code, headers=exc.headers
                )(scope, receive, send)
            except SQLAlchemyError:
                return await JSONResponse(
                    {"detail": "Authentication temporarily unavailable"},
                    503,
                    headers={"Cache-Control": "no-store, private"},
                )(scope, receive, send)

        async def guarded(message):
            response_headers = message.get("headers", [])
            sets_cookie = any(k.lower() == b"set-cookie" for k, _ in response_headers)
            if (private or sets_cookie) and message["type"] == "http.response.start":
                vary = {
                    field.strip().lower(): field.strip()
                    for key, value in response_headers
                    if key.lower() == b"vary"
                    for field in value.split(b",")
                    if field.strip()
                }
                vary.setdefault(b"cookie", b"Cookie")
                vary.setdefault(b"origin", b"Origin")
                variation = b"*" if b"*" in vary else b", ".join(vary.values())
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower()
                    not in {b"cache-control", b"vary", *(({b"x-robots-tag"} if rider_link else set()))}
                ]
                extra = [
                    (b"cache-control", b"no-store, private"),
                    (b"vary", variation),
                ]
                if rider_link:
                    extra.append((b"x-robots-tag", b"noindex, nofollow"))
                message = dict(
                    message,
                    headers=headers + extra,
                )
            await send(message)

        media_upload = request.url.path.startswith("/api/v1/media/merchant/") or (
            request.method == "POST"
            and bool(
                re.fullmatch(
                    r"/api/v1/reviews/threads/[0-9a-fA-F-]{36}/photos", request.url.path
                )
            )
        )
        evidence_upload = request.method == "POST" and bool(
            re.fullmatch(
                r"/api/v1/commerce/orders/[0-9a-fA-F-]{36}/disputes/[0-9a-fA-F-]{36}/evidence/[0-9a-fA-F-]{36}",
                request.url.path,
            )
        )
        conversation_body = request.url.path.startswith(
            (
                "/api/v1/conversations",
                "/api/v1/commerce/",
                "/api/v1/reviews/",
                "/api/v1/engagement/",
            )
        )
        limit = (
            settings.DISPUTE_PHOTO_MAX_BYTES
            if evidence_upload
            else settings.MEDIA_MAX_BYTES + 65536
            if media_upload
            else (65536 if conversation_body else settings.AUTH_MAX_BODY_BYTES)
        )
        if (
            mobile_auth
            or rider_link
            or request.url.path.startswith("/api/v1/auth/")
            or media_upload
            or conversation_body
        ):
            try:
                too_large = int(request.headers.get("content-length", "0")) > limit
            except ValueError:
                too_large = True
            if too_large:
                return await JSONResponse({"detail": "Request too large"}, 413)(
                    scope, receive, guarded
                )
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if (
                request.url.path.startswith("/api/v1/auth/")
                or mobile_auth
                or rider_link
                or media_upload
                or conversation_body
            ) and message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, "Request too large")
            return message

        await self.app(scope, limited_receive, guarded)
