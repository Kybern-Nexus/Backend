from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import ValidationError

from api.modules.commerce.fulfilment import snapshot
from api.modules.commerce.fulfilment_schemas import Address, Choice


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


def test_fulfilment_snapshot_rejects_quotes_when_shipping_is_disabled():
    import pytest
    from fastapi import HTTPException

    from api.v1.utils.config import settings
    assert not settings.SHIPPING_ENABLED
    choice = Choice(method="delivery", expected_settings_revision=0, expected_fee_minor=1,
        address=Address(recipient="Synthetic Buyer", phone="08030000001",line="10 Synthetic Market Road",city="Akure",state="Ondo"),
        shipping_quote_id=uuid4(), shipping_option_id=uuid4())
    with patch("api.modules.commerce.fulfilment.view", return_value={"revision":0,"terms":{"delivery":{"enabled":True}}}):
        with pytest.raises(HTTPException, match="Live shipping quotes are unavailable"):
            snapshot(MagicMock(), SimpleNamespace(id=uuid4()), choice, buyer_id=uuid4())
