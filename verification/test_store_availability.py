"""Physical doors and device presence do not confer or revoke sales authority."""

# ruff: noqa: F401,F811
import pytest
from fastapi import HTTPException

from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession
from api.modules.pricepal.service import decide
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_conversations import catalog, chat, identity, work
from verification.test_pricepal_service import request

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "automatic,accepting", [(True, True), (False, True), (True, False)]
)
def test_away_closed_store_preserves_explicit_marts_and_online_order_authority(
    chat, automatic, accepting
):
    factory, seller, buyer, store_id, _, nid = chat
    with factory.begin() as db:
        store = db.get(Store, store_id)
        store.merchant_presence = "away"
        store.business_hours = dict.fromkeys(
            ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        )
        store.accepting_orders = accepting
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                expected_version=0, rules=schemas.Rules(automatic_sales=automatic)
            ),
        )
        assert conversations.can_act(db, db.get(NegotiationSession, nid), store) is (
            automatic and accepting
        )
        if automatic and accepting:
            result = decide(db, db.get(User, buyer), nid, request(db, nid))
            assert result["decision_id"]
        else:
            with pytest.raises(HTTPException) as denied:
                decide(db, db.get(User, buyer), nid, request(db, nid))
            assert denied.value.status_code == 409
