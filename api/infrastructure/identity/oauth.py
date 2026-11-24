"""Google adapter with database state, browser binding, PKCE and nonce validation."""

import base64
import hashlib
import hmac
import secrets
import json
from datetime import timedelta
from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from google_auth_oauthlib.flow import Flow
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.v1.app.user.models.user_model import User
from api.v1.app.user.models.anonymous_user import GUEST_COOKIE
from api.v1.app.enums.enums import AuthProvider
from .models import OAuthAttempt, OAuthIdentity
from . import sessions, csrf
from .guests import claim_for_sign_in
from .http import router, check_csrf, PRIVATE


def canonical_google_scopes(response):
    """Normalize Google's equivalent short scope aliases; reject other changes."""
    try:
        payload = response.json()
        raw = payload.get("scope")
        if isinstance(raw, str):
            aliases = {
                "email": "https://www.googleapis.com/auth/userinfo.email",
                "profile": "https://www.googleapis.com/auth/userinfo.profile",
            }
            scopes = {aliases.get(value, value) for value in raw.split()}
            expected = {"openid", *aliases.values()}
            if scopes == expected:
                payload["scope"] = " ".join(sorted(scopes))
                response._content = json.dumps(payload).encode()
    except (ValueError, AttributeError):
        pass  # Malformed/changed grants still go through OAuthlib validation.
    return response


def derived(purpose, state):
    return hmac.new(
        settings.SECRET_KEY.get_secret_value().encode(),
        (purpose + ":" + state).encode(),
        hashlib.sha256,
    ).hexdigest()


def flow(state):
    if (
        not settings.GOOGLE_CLIENT_ID
        or not settings.GOOGLE_CLIENT_SECRET.get_secret_value()
        or not settings.GOOGLE_REDIRECT_URI
    ):
        raise HTTPException(503, "Google sign-in is not configured", headers=PRIVATE)
    current = Flow.from_client_config(
        {
            "web": {
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET.get_secret_value(),
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
            }
        },
        scopes=[
            "openid",
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/userinfo.profile",
        ],
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
        state=state,
        code_verifier=derived("oauth-pkce", state),
        autogenerate_code_verifier=False,
    )
    current.oauth2session.verify = settings.SERVICE_CA_FILE or True
    current.oauth2session.register_compliance_hook(
        "access_token_response", canonical_google_scopes
    )
    return current


def exchange(state, code):
    import google.oauth2.id_token
    from google.auth.transport.requests import Request as GoogleRequest
    import requests

    current = flow(state)
    current.fetch_token(code=code, timeout=settings.IO_TIMEOUT_SECONDS)
    session = requests.Session()
    session.verify = settings.SERVICE_CA_FILE or True

    class BoundedRequest(GoogleRequest):
        def __call__(self, *args, **kwargs):
            kwargs["timeout"] = settings.IO_TIMEOUT_SECONDS
            return super().__call__(*args, **kwargs)

    try:
        return google.oauth2.id_token.verify_oauth2_token(
            current.credentials.id_token,
            BoundedRequest(session=session),
            audience=settings.GOOGLE_CLIENT_ID,
        )
    finally:
        session.close()


@router.post("/google/start")
def start(request: Request, response: Response, db: Session = Depends(get_db)):
    check_csrf(request, db)
    state, browser = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    current = flow(state)
    challenge = (
        base64.urlsafe_b64encode(
            hashlib.sha256(derived("oauth-pkce", state).encode()).digest()
        )
        .rstrip(b"=")
        .decode()
    )
    url, _ = current.authorization_url(
        state=state,
        nonce=derived("oauth-nonce", state),
        code_challenge=challenge,
        code_challenge_method="S256",
    )
    db.add(
        OAuthAttempt(
            state_digest=sessions.digest(state),
            browser_digest=sessions.digest(browser),
            expires_at=sessions.utcnow() + timedelta(minutes=10),
        )
    )
    db.commit()
    response.set_cookie(
        sessions.cookie_names(settings)["oauth"],
        browser,
        max_age=600,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    response.headers.update(PRIVATE)
    return {"authorization_url": url}


def failure(reason):
    """Fixed diagnostic codes only; never expose provider errors or credentials."""
    return RedirectResponse(
        settings.FRONTEND_URL.rstrip('/') + '/login?error=' + reason,
        status_code=303, headers={**PRIVATE, 'X-Auth-Error': reason},
    )


@router.get("/google/callback")
def callback(request: Request, db: Session = Depends(get_db)):
    state, code = (
        request.query_params.get("state", ""),
        request.query_params.get("code", ""),
    )
    browser = request.cookies.get(sessions.cookie_names(settings)["oauth"], "")

    if not state or len(state) > 128 or not code or len(code) > 4096:
        return failure('invalid_oauth')
    attempt = db.execute(
        select(OAuthAttempt)
        .where(OAuthAttempt.state_digest == sessions.digest(state))
        .with_for_update()
    ).scalar_one_or_none()
    if not attempt or attempt.expires_at <= sessions.utcnow():
        return failure('invalid_oauth')
    existing_session = csrf.session_from_cookies(db, request.cookies, settings)
    if attempt.consumed_at:
        # A refresh may repeat a completed callback after its short-lived OAuth
        # cookie was cleared. Only its exact issued session can acknowledge it.
        if (attempt.completed_session_id and existing_session
            and attempt.completed_session_id == existing_session.id
            and (not browser or hmac.compare_digest(attempt.browser_digest, sessions.digest(browser)))):
            return RedirectResponse(settings.FRONTEND_URL.rstrip('/') + '/callback', status_code=303, headers=PRIVATE)
        return failure('invalid_oauth')
    if not browser or not hmac.compare_digest(attempt.browser_digest, sessions.digest(browser)):
        return failure('invalid_oauth')
    attempt.consumed_at = sessions.utcnow()
    db.commit()  # Consume before the external, single-use code exchange.
    try:
        info = exchange(state, code)
    except Exception as error:
        from api.infrastructure.telemetry import diagnostic
        import requests

        reason = "google_exchange_failed"
        if isinstance(error, requests.exceptions.SSLError):
            reason = "google_tls_failed"
        elif isinstance(error, requests.exceptions.Timeout):
            reason = "google_timeout"
        elif getattr(error, "error", None) == "invalid_client":
            reason = "google_client_configuration"
        elif getattr(error, "error", None) == "invalid_grant":
            reason = "google_code_rejected"
        elif isinstance(error, Warning) and hasattr(error, "new_scope"):
            reason = "google_scope_mismatch"
        diagnostic("auth." + reason)
        return failure(reason)
    if not isinstance(info, dict):
        return failure("invalid_identity")
    nonce = info.get("nonce")
    if (
        not isinstance(nonce, str)
        or not hmac.compare_digest(
            nonce.encode(), derived("oauth-nonce", state).encode()
        )
        or info.get("email_verified") is not True
        or not isinstance(info.get("sub"), str)
        or not 0 < len(info["sub"]) <= 255
        or not isinstance(info.get("email"), str)
    ):
        return failure('invalid_identity')
    from pydantic import EmailStr, TypeAdapter, ValidationError
    try:
        info['email'] = str(TypeAdapter(EmailStr).validate_python(info['email'])).lower()
    except ValidationError:
        return failure('invalid_identity')
    identity = db.get(OAuthIdentity, info["sub"])
    if identity:
        user = db.execute(
            select(User).where(User.id == identity.user_id).with_for_update()
        ).scalar_one()
    else:
        existing_user = db.execute(
            select(User).where(User.email == info["email"]).with_for_update()
        ).scalar_one_or_none()
        if existing_user:
            if not existing_user.is_active or existing_user.deleted_at:
                return failure('account_unavailable')
            if not existing_user.email_verified:
                existing_user.email_verified = True
            user = existing_user
            db.add(OAuthIdentity(subject=info["sub"], user_id=user.id))
        else:
            name = str(info.get("name") or "Customer").split(" ", 1)
            user = User(
                email=info["email"],
                first_name=name[0][:50],
                last_name=(name[1] if len(name) > 1 else "")[:50],
                email_verified=True,
                auth_provider=AuthProvider.GOOGLE,
            )
            db.add(user)
            db.flush()
            db.add(OAuthIdentity(subject=info["sub"], user_id=user.id))
    previous = csrf.session_from_cookies(db, request.cookies, settings)
    if previous:
        previous.revoked_at = sessions.utcnow()
    try:
        claim_for_sign_in(db, request.cookies.get(GUEST_COOKIE), user.id)
        pair = sessions.create(db, user, settings, strength='google')
    except sessions.InvalidSession:
        db.rollback()
        return failure('account_unavailable')
    except HTTPException as error:
        if error.status_code != 409:
            raise
        db.rollback()
        return failure('guest_cart_conflict')
    attempt.completed_session_id = pair.session_id
    db.commit()
    response = RedirectResponse(
        settings.FRONTEND_URL.rstrip("/") + "/callback",
        status_code=303,
        headers=PRIVATE,
    )
    sessions.set_cookies(response, pair, settings)
    response.delete_cookie(
        sessions.cookie_names(settings)["oauth"],
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    response.delete_cookie(
        GUEST_COOKIE,
        path="/",
        httponly=True,
        secure=settings.ENVIRONMENT == "production",
        samesite="lax",
    )
    return response
