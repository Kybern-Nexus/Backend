"""Synchronizer CSRF with a separate short-lived signed pre-login challenge."""

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit
from itsdangerous import URLSafeTimedSerializer, BadSignature
from .sessions import (
    authenticate,
    refresh_session,
    InvalidSession,
    csrf_token,
    cookie_names,
)


class InvalidCSRF(Exception):
    pass


def origin_allowed(headers, settings):
    origin = headers.get("origin")
    if not origin:
        referer = headers.get("referer")
        try:
            parsed = urlsplit(referer or "")
            origin = f"{parsed.scheme}://{parsed.netloc}"
        except ValueError:
            return False
    normalized = origin.rstrip("/")
    allowed = {c.rstrip("/") for c in settings.CORS_ORIGINS}
    if getattr(settings, "FRONTEND_URL", None):
        allowed.add(settings.FRONTEND_URL.rstrip("/"))
    return normalized in allowed


def preauth_signer(settings):
    return URLSafeTimedSerializer(
        settings.SECRET_KEY.get_secret_value(), salt="browser-preauth-v1"
    )


def preauth_csrf(cookie, settings):
    try:
        value = preauth_signer(settings).loads(cookie, max_age=600)
        if not isinstance(value, str) or len(value) != 64:
            raise InvalidCSRF()
    except (BadSignature, TypeError):
        raise InvalidCSRF() from None
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        ("preauth-csrf:" + cookie).encode(),
        hashlib.sha256,
    ).hexdigest()


def session_from_cookies(db, cookies, settings):
    names = cookie_names(settings)
    if cookies.get(names["access"]):
        try:
            return authenticate(db, cookies[names["access"]], settings)[1]
        except InvalidSession:
            pass
    if cookies.get(names["refresh"]):
        try:
            return refresh_session(db, cookies[names["refresh"]])[0]
        except InvalidSession:
            pass
    return None


def bootstrap(db, cookies, response, settings):
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Vary"] = "Cookie, Origin"
    session = session_from_cookies(db, cookies, settings)
    if session:
        return csrf_token(session, settings)
    existing = cookies.get(cookie_names(settings)["preauth"])
    if existing:
        try:
            return preauth_csrf(existing, settings)
        except InvalidCSRF:
            pass
    cookie = preauth_signer(settings).dumps(secrets.token_hex(32))
    response.set_cookie(
        cookie_names(settings)["preauth"],
        cookie,
        max_age=600,
        secure=settings.ENVIRONMENT == "production",
        httponly=True,
        samesite="lax",
        path="/",
    )
    return preauth_csrf(cookie, settings)


def validate(db, cookies, headers, settings):
    if not origin_allowed(headers, settings):
        raise InvalidCSRF()
    actual = headers.get("x-csrf-token", "")
    if not isinstance(actual, str) or len(actual) != 64:
        raise InvalidCSRF()
    session = session_from_cookies(db, cookies, settings)
    if session:
        expected = csrf_token(session, settings)
    else:
        expected = preauth_csrf(
            cookies.get(cookie_names(settings)["preauth"]), settings
        )
    if not hmac.compare_digest(actual.encode("utf-8"), expected.encode("ascii")):
        raise InvalidCSRF()
