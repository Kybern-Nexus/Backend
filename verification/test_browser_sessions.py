"""Real database checks for cookie session rotation, replay and CSRF isolation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import jwt
import pytest
from fastapi import Response
from sqlalchemy import select, delete
from verification.test_durable_jobs import work  # noqa: F401 - shared isolated DB fixture
from api.infrastructure.identity import sessions, csrf
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def identity(work):
    factory, user_id, _, _ = work
    with factory.begin() as db:
        db.get(User, user_id).email_verified = True
    try:
        yield factory, user_id
    finally:
        with factory.begin() as db:
            ids = select(BrowserSession.id).where(BrowserSession.user_id == user_id)
            db.execute(
                delete(RefreshCredential).where(RefreshCredential.session_id.in_(ids))
            )
            db.execute(delete(BrowserSession).where(BrowserSession.user_id == user_id))


def issue(identity):
    with identity[0].begin() as db:
        return sessions.create(db, db.get(User, identity[1]), settings)


def test_only_minimal_access_claims_and_hashed_refresh_are_stored(identity):
    pair = issue(identity)
    claims = jwt.decode(
        pair.access,
        settings.SECRET_KEY.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.AUTH_TOKEN_AUDIENCE,
        issuer=settings.AUTH_TOKEN_ISSUER,
    )
    assert set(claims) == {
        "sub",
        "sid",
        "ver",
        "iss",
        "aud",
        "iat",
        "exp",
        "jti",
        "typ",
    }
    assert pair.access not in repr(pair) and pair.refresh not in repr(pair)
    with identity[0]() as db:
        user, session = sessions.authenticate(db, pair.access, settings)
        assert user.id == identity[1] and session.id == pair.session_id
        credential = db.get(RefreshCredential, sessions.digest(pair.refresh))
        assert credential and credential.digest != pair.refresh


def test_replayed_refresh_revokes_all_credentials_in_the_family(identity):
    first = issue(identity)
    with identity[0].begin() as db:
        second = sessions.rotate(db, first.refresh, settings)
    assert first.refresh != second.refresh
    with identity[0].begin() as db:
        assert sessions.rotate(db, first.refresh, settings) is None
    with identity[0]() as db:
        for pair in [first, second]:
            with pytest.raises(sessions.InvalidSession):
                sessions.authenticate(db, pair.access, settings)
            with pytest.raises(sessions.InvalidSession):
                sessions.refresh_session(db, pair.refresh)


def test_concurrent_rotation_has_one_success_and_then_revokes_family(identity):
    pair = issue(identity)

    def attempt(_):
        with identity[0].begin() as db:
            return sessions.rotate(db, pair.refresh, settings)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sum(result is not None for result in results) == 1
    with identity[0]() as db:
        assert db.get(BrowserSession, pair.session_id).revoked_at is not None
        assert (
            len(
                db.execute(
                    select(RefreshCredential).where(
                        RefreshCredential.session_id == pair.session_id
                    )
                )
                .scalars()
                .all()
            )
            == 2
        )


def test_expiry_suspension_and_revocation_are_authoritative(identity):
    pair = issue(identity)
    with identity[0]() as db:
        with pytest.raises(sessions.InvalidSession):
            sessions.authenticate(
                db, pair.access, settings, now=sessions.utcnow() + timedelta(days=31)
            )
    with identity[0].begin() as db:
        db.get(User, identity[1]).is_active = False
    with identity[0]() as db:
        with pytest.raises(sessions.InvalidSession):
            sessions.authenticate(db, pair.access, settings)
    with identity[0].begin() as db:
        db.get(User, identity[1]).is_active = True
        sessions.revoke_user(db, identity[1])
    with identity[0]() as db:
        with pytest.raises(sessions.InvalidSession):
            sessions.authenticate(db, pair.access, settings)


def test_legacy_wrong_audience_wrong_signature_and_swapped_credentials_fail(identity):
    pair = issue(identity)
    key = settings.SECRET_KEY.get_secret_value()
    claims = jwt.decode(
        pair.access, key, algorithms=["HS256"], audience=settings.AUTH_TOKEN_AUDIENCE
    )
    tokens = [
        pair.refresh,
        jwt.encode({**claims, "aud": "other-client"}, key, algorithm="HS256"),
        jwt.encode(
            claims, "synthetic-other-signing-key-long-enough", algorithm="HS256"
        ),
        jwt.encode(
            {"sub": str(identity[1]), "exp": sessions.utcnow() + timedelta(minutes=5)},
            key,
            algorithm="HS256",
        ),
    ]
    with identity[0]() as db:
        for token in tokens:
            with pytest.raises(sessions.InvalidSession):
                sessions.authenticate(db, token, settings)
        with pytest.raises(sessions.InvalidSession):
            sessions.refresh_session(db, pair.access)


def test_session_csrf_rejects_forgery_and_hostile_same_site_origin(identity):
    pair = issue(identity)
    names = sessions.cookie_names(settings)
    cookies = {names["access"]: pair.access, names["refresh"]: pair.refresh}
    with identity[0]() as db:
        response = Response()
        token = csrf.bootstrap(db, cookies, response, settings)
        assert response.headers["cache-control"] == "no-store, private"
        csrf.validate(
            db,
            cookies,
            {"origin": settings.CORS_ORIGINS[0], "x-csrf-token": token},
            settings,
        )
        for headers in [
            {},
            {"origin": settings.CORS_ORIGINS[0]},
            {"origin": "http://evil.localhost:3000", "x-csrf-token": token},
            {"origin": settings.CORS_ORIGINS[0], "x-csrf-token": "f" * 64},
        ]:
            with pytest.raises(csrf.InvalidCSRF):
                csrf.validate(db, cookies, headers, settings)


def test_preauth_csrf_cannot_replace_an_authenticated_session_challenge(identity):
    from http.cookies import SimpleCookie

    names = sessions.cookie_names(settings)
    with identity[0]() as db:
        response = Response()
        token = csrf.bootstrap(db, {}, response, settings)
        parsed = SimpleCookie(response.headers["set-cookie"])
        cookies = {names["preauth"]: parsed[names["preauth"]].value}
        headers = {"origin": settings.CORS_ORIGINS[0], "x-csrf-token": token}
        csrf.validate(db, cookies, headers, settings)
        with pytest.raises(csrf.InvalidCSRF):
            csrf.validate(db, {}, headers, settings)
    pair = issue(identity)
    cookies[names["access"]] = pair.access
    with identity[0]() as db:
        with pytest.raises(csrf.InvalidCSRF):
            csrf.validate(db, cookies, headers, settings)


def test_production_cookies_and_clear_operations_match_security_attributes(identity):
    pair = issue(identity)
    production = settings.model_copy(update={"ENVIRONMENT": "production"})
    response = Response()
    sessions.set_cookies(response, pair, production)
    for value in response.headers.getlist("set-cookie"):
        assert value.startswith("__Host-")
        assert all(
            flag in value for flag in ["Secure", "HttpOnly", "Path=/", "SameSite=lax"]
        )
        assert "Domain=" not in value
    response = Response()
    sessions.clear_cookies(response, production)
    assert all(
        "Max-Age=0" in v and "Secure" in v
        for v in response.headers.getlist("set-cookie")
    )


def test_expired_consumed_credential_still_revokes_live_successor(identity):
    first = issue(identity)
    with identity[0].begin() as db:
        second = sessions.rotate(db, first.refresh, settings)
    with identity[0].begin() as db:
        db.get(RefreshCredential, sessions.digest(first.refresh)).expires_at = (
            sessions.utcnow() - timedelta(seconds=1)
        )
    with identity[0].begin() as db:
        assert sessions.rotate(db, first.refresh, settings) is None
    with identity[0]() as db:
        with pytest.raises(sessions.InvalidSession):
            sessions.authenticate(db, second.access, settings)
