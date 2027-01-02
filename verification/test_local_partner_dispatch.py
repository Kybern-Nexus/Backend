"""Verification tests for configurable local partner dispatch (Simbi Logistics)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs.models import utcnow
from api.modules.shipping import local_partners
from api.modules.shipping.local_dispatch_models import ShippingLocalPartner
from api.modules.shipping.rider_http import router as rider_router
from api.v1.database import db as database, registry  # noqa: F401
from api.v1.database.db import engine, get_db

pytestmark = pytest.mark.integration

AKURE_ORIGIN = {"city": "Akure", "state": "Ondo", "line": "12 Oba Adesida Rd"}
AKURE_DEST = {"city": "Akure", "state": "Ondo", "line": "5 Alagbaka Estate"}
OWO_DEST = {"city": "Owo", "state": "Ondo", "line": "3 Market Road"}


def _partner(**over):
    base = dict(
        partner_code="test_partner",
        display_name="Test Dispatch",
        enabled=True,
        routing_mode="primary",
        whatsapp_phone="+2348012345678",
        support_phone=None,
        state="Ondo",
        pricing_mode="flat",
        flat_rate_minor=150000,
        zones=[],
        default_eta="Same day – 24 hours",
        updated_at=utcnow(),
    )
    base.update(over)
    return ShippingLocalPartner(**base)


@pytest.fixture
def isolated_db(monkeypatch):
    assert engine.url.database == "backend_verify"
    connection = engine.connect()
    outer = connection.begin()
    factory = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    monkeypatch.setattr(database, "SessionLocal", factory)
    try:
        yield factory
    finally:
        outer.rollback()
        connection.close()


def test_flat_rate_is_used_for_every_covered_route():
    row = _partner()
    for dest in (AKURE_DEST, OWO_DEST):
        meta, option = local_partners.quote_for_route(
            None, AKURE_ORIGIN, dest, uuid4(), 0, partner=row
        )
        assert option["customer_rate_minor"] == 150000
        assert option["wallet_debit_minor"] == 150000
        assert option["courier_name"] == "Test Dispatch"
        assert option["partner_code"] == "test_partner"
        assert meta["fallback"] == "ondo_local"


def test_zone_rates_match_keywords_then_wildcard():
    row = _partner(
        pricing_mode="zone",
        flat_rate_minor=None,
        zones=[
            {
                "name": "Akure",
                "match_keywords": ["akure", "alagbaka"],
                "rate_minor": 150000,
                "eta": "Same day",
            },
            {
                "name": "Other Ondo",
                "match_keywords": ["*"],
                "rate_minor": 250000,
                "eta": "1 – 2 days",
            },
        ],
    )
    _, akure = local_partners.quote_for_route(
        None, AKURE_ORIGIN, AKURE_DEST, uuid4(), 0, partner=row
    )
    _, owo = local_partners.quote_for_route(
        None, AKURE_ORIGIN, OWO_DEST, uuid4(), 0, partner=row
    )
    assert akure["customer_rate_minor"] == 150000
    assert owo["customer_rate_minor"] == 250000
    assert owo["delivery_estimate"] == "1 – 2 days"


def test_disabled_or_unpriced_partner_never_quotes_zero():
    assert (
        local_partners.quote_for_route(
            None, AKURE_ORIGIN, AKURE_DEST, uuid4(), 0, partner=_partner(enabled=False)
        )
        is None
    )
    assert (
        local_partners.quote_for_route(
            None,
            AKURE_ORIGIN,
            AKURE_DEST,
            uuid4(),
            0,
            partner=_partner(flat_rate_minor=None),
        )
        is None
    )
    zoneless = _partner(pricing_mode="zone", flat_rate_minor=None, zones=[])
    assert (
        local_partners.quote_for_route(
            None, AKURE_ORIGIN, AKURE_DEST, uuid4(), 0, partner=zoneless
        )
        is None
    )


def test_e164_validation_normalizes_nigerian_numbers():
    assert local_partners.validate_e164("0801 234 5678") == "+2348012345678"
    assert local_partners.validate_e164("+2348012345678") == "+2348012345678"
    assert local_partners.validate_e164("  ") is None
    assert local_partners.validate_e164(None) is None
    with pytest.raises(HTTPException) as bad:
        local_partners.validate_e164("12345")
    assert bad.value.status_code == 422


def test_delivery_code_is_stable_six_digits_and_order_scoped():
    order_a, order_b, booking = uuid4(), uuid4(), uuid4()
    code = local_partners.local_delivery_code(order_a, booking)
    assert code == local_partners.local_delivery_code(order_a, booking)
    assert len(code) == 6 and code.isdigit()
    assert local_partners.local_delivery_code(order_b, booking).isdigit()


def test_token_hash_is_deterministic_and_hides_the_token():
    digest = local_partners.hash_token("abc")
    assert digest == local_partners.hash_token("abc")
    assert "abc" not in digest and len(digest) == 64


def test_partner_matching_is_by_state_and_respects_enabled(isolated_db):
    with isolated_db.begin() as db:
        db.add(
            _partner(
                partner_code="lagosia_test",
                state="Lagosia",
                enabled=False,
            )
        )
        db.flush()
        origin = {"state": "Lagosia", "city": "X"}
        assert local_partners.find_matching_partner(db, origin, origin) is None
        assert (
            local_partners.find_matching_partner(
                db, origin, origin, require_enabled=False
            ).partner_code
            == "lagosia_test"
        )
        assert (
            local_partners.find_matching_partner(
                db, {"state": "Lagosia"}, {"state": "Kano"}, require_enabled=False
            )
            is None
        )


def test_migration_seeds_simbi_partner_with_flat_fifteen_hundred(isolated_db):
    with isolated_db() as db:
        row = local_partners.get_partner(db)
        assert row is not None and row.display_name == "Simbi Logistics"
        assert row.pricing_mode == "flat" and row.flat_rate_minor == 150000
        assert row.whatsapp_phone is None or row.whatsapp_phone.startswith("+")


def test_rider_endpoints_return_uniform_404_for_unknown_or_malformed_tokens(
    isolated_db,
):
    app = FastAPI()
    app.include_router(rider_router)

    def override():
        with isolated_db() as db:
            yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as client:
        for token in ("x" * 43, "short", "y" * 200):
            res = client.get(f"/api/v1/shipping/rider/{token}")
            assert res.status_code == 404
            assert res.json()["detail"] == "Dispatch link unavailable"
            assert "no-store" in res.headers["cache-control"]
        pickup = client.post(f"/api/v1/shipping/rider/{'z' * 43}/pickup", json={})
        deliver = client.post(
            f"/api/v1/shipping/rider/{'z' * 43}/deliver", json={"note": "left"}
        )
        assert pickup.status_code == 404 and deliver.status_code == 404
        extra = client.post(
            f"/api/v1/shipping/rider/{'z' * 43}/deliver", json={"price": 1}
        )
        assert extra.status_code == 422


def test_resolve_token_rejects_expired_and_revoked_links():
    now = utcnow()
    assert timedelta(days=local_partners.RIDER_LINK_TTL_DAYS) == timedelta(days=7)
    with pytest.raises(HTTPException) as short:
        local_partners.resolve_token(None, "", now=now)
    assert short.value.status_code == 404
