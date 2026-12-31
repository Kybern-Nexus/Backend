"""Browser credential transport. Session secrets never appear in JSON."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .limiting import BrowserRateLimit as RateLimiter
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from api.v1.utils.passwords import pwd_context
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.schemas.requests.user import SignInUser
from . import sessions, csrf
from .transport import bearer_token
from .guests import claim_for_sign_in
from api.v1.app.user.models.anonymous_user import GUEST_COOKIE

router = APIRouter(prefix="/api/v1/auth", tags=["Browser Sessions"])
login_limiter = RateLimiter(times=5, minutes=1)
_DUMMY_HASH = pwd_context.hash("NonAccountTimingPassword!123")
PRIVATE = {"Cache-Control": "no-store, private", "Vary": "Cookie, Origin"}


def denied():
    return HTTPException(
        status_code=401, detail="Authentication required", headers=PRIVATE
    )


def authenticate_native(request, db, token):
    from api.modules.mobile_auth.http import authenticate_mobile_bearer

    if (
        getattr(request.state, "native_token", None) != token
        or getattr(request.state, "native_db", None) is not db
    ):
        try:
            user, session = authenticate_mobile_bearer(db, token, settings)
        except sessions.InvalidSession:
            raise denied() from None
        request.state.browser_session = session
        request.state.user = user
        request.state.native_token = token
        request.state.native_db = db
    return request.state.user


def check_csrf(request, db):
    token = bearer_token(request)
    if token is not None:
        # Handler-level checks and middleware share this authenticated exemption.
        authenticate_native(request, db, token)
        return
    try:
        csrf.validate(db, request.cookies, request.headers, settings)
    except csrf.InvalidCSRF:
        raise HTTPException(
            status_code=403, detail="Invalid request verification", headers=PRIVATE
        ) from None


def user_payload(user, db: Session | None = None):
    store_id = None
    if db is not None:
        store_id = db.execute(
            select(Store.id)
            .where(Store.owner_id == user.id, Store.deleted_at.is_(None))
            .limit(1)
        ).scalar_one_or_none()
    return {
        "id": str(user.id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "role": user.role.value,
        "has_store": store_id is not None,
        "store_id": str(store_id) if store_id else None,
    }


async def current_user(request: Request, db: Session = Depends(get_db)):
    # SQLAlchemy/psycopg2 are synchronous. A pool checkout must never block the
    # event loop that lets other requests finish and return their connections.
    return await run_in_threadpool(_current_user, request, db)


def _current_user(request, db):
    try:
        access_cookie = request.cookies.get(sessions.cookie_names(settings)["access"])
        token = bearer_token(request)
        if token is not None:
            return authenticate_native(request, db, token)
        user, session = sessions.authenticate(db, access_cookie, settings)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_csrf(request, db)
        request.state.browser_session = session
        request.state.user = user
        return user
    except sessions.InvalidSession:
        raise denied() from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
            headers=PRIVATE,
        ) from None


@router.get("/csrf")
def csrf_bootstrap(request: Request, response: Response, db: Session = Depends(get_db)):
    return {"csrf_token": csrf.bootstrap(db, request.cookies, response, settings)}


@router.get("/session")
def read_session(
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return {"user_data": user_payload(user, db)}


@router.post("/login", dependencies=[Depends(login_limiter)])
def login(
    body: SignInUser,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        check_csrf(request, db)
        # The user lock serializes password reset and login to prevent stale-password sessions.
        user = db.execute(
            select(User).where(User.email == str(body.email).lower()).with_for_update()
        ).scalar_one_or_none()
        try:
            valid = pwd_context.verify(
                body.password,
                user.hashed_password if user and user.hashed_password else _DUMMY_HASH,
            )
        except (ValueError, TypeError):
            valid = False
        if (
            valid
            and user
            and user.is_active
            and user.deleted_at is None
            and not user.email_verified
        ):
            raise HTTPException(
                403,
                "Verify your email before signing in",
                headers={**PRIVATE, "X-Auth-Error": "email_verification_required"},
            )
        if not valid or not sessions.eligible(user):
            from api.infrastructure.telemetry import diagnostic

            diagnostic(
                "auth.login_password_rejected"
                if not valid
                else "auth.login_account_ineligible"
            )
            raise HTTPException(
                status_code=401, detail="Invalid email or password", headers=PRIVATE
            )
        previous = csrf.session_from_cookies(db, request.cookies, settings)
        if previous:
            previous.revoked_at = sessions.utcnow()
        claim_for_sign_in(db, request.cookies.get(GUEST_COOKIE), user.id)
        pair = sessions.create(db, user, settings)
        payload = user_payload(user, db)
        db.commit()
        sessions.set_cookies(response, pair, settings)
        response.delete_cookie(
            GUEST_COOKIE,
            path="/",
            httponly=True,
            secure=settings.ENVIRONMENT == "production",
            samesite="lax",
        )
        response.headers.update(PRIVATE)
        return {"message": "Signed in successfully", "user_data": payload}
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
            headers=PRIVATE,
        ) from None


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        check_csrf(request, db)
        pair = sessions.rotate(
            db,
            request.cookies.get(sessions.cookie_names(settings)["refresh"]),
            settings,
        )
        db.commit()  # Includes replay revocation even when rotation returns None.
        if pair is None:
            raise sessions.InvalidSession()
        sessions.set_cookies(response, pair, settings)
        response.headers.update(PRIVATE)
        return {"message": "Session refreshed"}
    except sessions.InvalidSession:
        result = JSONResponse(
            {"detail": "Authentication required"}, status_code=401, headers=PRIVATE
        )
        # An anonymous probe has no account credentials to clear. Its response
        # must not overwrite cookies issued by a concurrent successful sign-in.
        names = sessions.cookie_names(settings)
        if request.cookies.get(names["refresh"]) or request.cookies.get(
            names["access"]
        ):
            sessions.clear_cookies(result, settings, preserve_guest=True)
        return result
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
            headers=PRIVATE,
        ) from None


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        check_csrf(request, db)
        session = csrf.session_from_cookies(db, request.cookies, settings)
        if session:
            session.revoked_at = sessions.utcnow()
        db.commit()
        sessions.clear_cookies(response, settings)
        response.headers.update(PRIVATE)
        return {"message": "Signed out"}
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
            headers=PRIVATE,
        ) from None


@router.post("/sessions/revoke-all")
def revoke_all_sessions(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Revoke every active web and mobile session belonging to the current user."""
    try:
        check_csrf(request, db)
        sessions.revoke_user(db, user.id)
        db.commit()
        sessions.clear_cookies(response, settings)
        response.headers.update(PRIVATE)
        return {"message": "Signed out of all devices"}
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
            headers=PRIVATE,
        ) from None


# All browser flows share this cookie-only router; legacy auth routes are unmounted.
from . import oauth, recovery, oauth_links  # noqa: E402,F401
