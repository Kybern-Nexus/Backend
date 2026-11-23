import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import ValidationError

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.fulfilment import snapshot
from api.modules.commerce.fulfilment_schemas import Address, Choice
from api.modules.shipping import crypto as ship_crypto, service as ship_service


def test_choice_schema_shipping_quote_validation():
    qid, oid = uuid4(), uuid4()
    addr = Address(
        recipient="Buyer Test",
        phone="08030000001",
        line="15 Awolowo Way, Ikeja",
        city="Ikeja",
        state="Lagos",
        country="NG",
    )
    c = Choice(
        method="delivery",
        expected_settings_revision=1,
        expected_fee_minor=250000,
        address=addr,
        shipping_quote_id=qid,
        shipping_option_id=oid,
    )
    assert c.shipping_quote_id == qid
    assert c.shipping_option_id == oid

    raised = False
    try:
        Choice(
            method="delivery",
            expected_settings_revision=1,
            expected_fee_minor=250000,
            address=addr,
            shipping_quote_id=qid,
        )
    except ValidationError:
        raised = True
    assert raised


def test_fulfilment_snapshot_accepts_verified_shipbubble_quote():
    from api.v1.utils.config import settings

    buyer_id = uuid4()
    store_id = uuid4()
    quote_id = uuid4()
    option_id = uuid4()
    now = utcnow()

    mock_store = SimpleNamespace(
        id=store_id,
        store_name="Kainos Gadgets",
        business_hours={},
    )
    mock_fulfilment_view = {
        "revision": 2,
        "terms": {
            "pickup": {"enabled": True, "fee_minor": 0, "ready_within_days": 1},
            "delivery": {
                "enabled": True,
                "coverage": "nationwide",
                "states": [],
                "fee_minor": 150000,
                "dispatch_within_days": 1,
                "estimated_min_days": 2,
                "estimated_max_days": 5,
                "instructions": "",
            },
        },
    }

    op = SimpleNamespace(
        id=quote_id,
        actor_id=buyer_id,
        store_id=store_id,
        kind="quote",
        state="complete",
        scope=ship_service.scope(settings),
        digest="d" * 64,
        expires_at=now + timedelta(minutes=10),
        encrypted_response="",
    )
    payload = {
        "public": {
            "options": [
                {
                    "option_id": str(option_id),
                    "courier_name": "GIG Logistics",
                    "customer_rate_minor": 325000,
                    "delivery_estimate": "2-3 days",
                }
            ]
        }
    }
    op.encrypted_response = ship_crypto.seal(
        json.dumps(payload), ship_service.aad(op, "response"), settings
    )

    mock_db = MagicMock()
    mock_db.get.return_value = op

    choice = Choice(
        method="delivery",
        expected_settings_revision=2,
        expected_fee_minor=325000,
        address=Address(
            recipient="Buyer Test",
            phone="08030000001",
            line="15 Awolowo Way, Ikeja",
            city="Ikeja",
            state="Lagos",
            country="NG",
        ),
        shipping_quote_id=quote_id,
        shipping_option_id=option_id,
    )

    with patch("api.modules.commerce.fulfilment.view", return_value=mock_fulfilment_view):
        result = snapshot(mock_db, mock_store, choice, buyer_id=buyer_id)

    assert result["status"] == "confirmed"
    assert result["fee_minor"] == 325000
    assert result["terms"]["courier_name"] == "GIG Logistics"
    assert result["terms"]["shipping_quote_id"] == str(quote_id)


if __name__ == "__main__":
    test_choice_schema_shipping_quote_validation()
    test_fulfilment_snapshot_accepts_verified_shipbubble_quote()
    print("ALL 2 SHIPBUBBLE CHECKOUT RATES TESTS PASSED")
