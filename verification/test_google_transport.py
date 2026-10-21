"""Google scope equivalence and TLS selection without contacting Google."""

import json
import pytest
from requests import Response
from oauthlib.oauth2.rfc6749.parameters import parse_token_response
from pydantic import SecretStr
from api.infrastructure.identity import oauth

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


def response(scope):
    r = Response()
    r.status_code = 200
    r._content = json.dumps(
        {"access_token": "synthetic-only", "token_type": "Bearer", "scope": scope}
    ).encode()
    return r


def test_google_equivalent_aliases_do_not_fail_scope_validation():
    r = response("openid email profile " + " ".join(SCOPES[1:]))
    with pytest.raises(Warning):
        parse_token_response(r.text, scope=SCOPES)
    normalized = oauth.canonical_google_scopes(r)
    result = parse_token_response(normalized.text, scope=SCOPES)
    assert set(result["scope"]) == set(SCOPES)


@pytest.mark.parametrize(
    "scope", ["openid email", "openid email profile unknown_scope"]
)
def test_missing_or_unrequested_scopes_still_fail(scope):
    r = response(scope)
    original = r.content
    assert oauth.canonical_google_scopes(r).content == original
    with pytest.raises(Warning):
        parse_token_response(r.text, scope=SCOPES)


def test_flow_token_exchange_preserves_custom_ca_and_pkce(monkeypatch):
    monkeypatch.setattr(oauth.settings, "GOOGLE_CLIENT_ID", "synthetic-client")
    monkeypatch.setattr(
        oauth.settings, "GOOGLE_CLIENT_SECRET", SecretStr("synthetic-secret")
    )
    monkeypatch.setattr(
        oauth.settings,
        "GOOGLE_REDIRECT_URI",
        "http://localhost:3000/api/v1/auth/google/callback",
    )
    monkeypatch.setattr(oauth.settings, "SERVICE_CA_FILE", "/synthetic/combined-ca.pem")
    flow = oauth.flow("synthetic-state")
    assert flow.oauth2session.verify == "/synthetic/combined-ca.pem"
    assert flow.code_verifier == oauth.derived("oauth-pkce", "synthetic-state")
    assert (
        oauth.canonical_google_scopes
        in flow.oauth2session.compliance_hook["access_token_response"]
    )
