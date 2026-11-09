"""Internal adapter integration, using synthetic evidence only, never legacy sales."""

# ruff: noqa: F811
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.pricepal.models import DecisionRecord
from api.modules.pricepal.purchases import UNAVAILABLE, PurchaseHistory, PurchaseScope
from api.modules.pricepal.service import decide
from api.v1.app.user.models.user_model import User
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401
from verification.test_pricepal_service import request

pytestmark = pytest.mark.integration


class SyntheticCommerce:
    def __init__(self, count, wrong_scope=False):
        self.count = count
        self.wrong_scope = wrong_scope
        self.revision = "synthetic-1"
        self.calls = 0

    def read(self, db, scope, *, as_of):
        self.calls += 1
        return PurchaseHistory(
            scope=PurchaseScope(uuid4(), scope.buyer_id) if self.wrong_scope else scope,
            observed_at=as_of,
            complete=True,
            completed_count=self.count,
            revision=self.revision,
        )


@pytest.mark.parametrize(
    "count,reason", [(0, "introductory_pricing"), (2, "loyalty_pricing")]
)
def test_only_verified_same_scope_commerce_activates_customer_pricing(
    chat, count, reason
):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                expected_version=0,
                rules=schemas.Rules(priorities=["new_customers", "loyalty"]),
            ),
        )
        unknown = decide(
            db, db.get(User, buyer), nid, request(db, nid), purchase_source=UNAVAILABLE
        )
        assert reason not in unknown["decision"]["reasons"]
        trusted = decide(
            db,
            db.get(User, buyer),
            nid,
            request(db, nid),
            purchase_source=SyntheticCommerce(count),
        )
        assert reason in trusted["decision"]["reasons"]
        assert (
            80000
            <= trusted["decision"]["total_minor"]
            <= unknown["decision"]["total_minor"]
        )
        record = db.get(DecisionRecord, UUID(trusted["decision_id"]))
        assert record.audit["purchase_history"]["completed_purchases"] == count
        assert record.audit["purchase_history"]["revision"] == "synthetic-1"
        assert "purchase_history" not in trusted
        assert "completed_purchases" not in trusted["decision"]


def test_wrong_store_evidence_cannot_activate_introductory_pricing(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                expected_version=0, rules=schemas.Rules(priorities=["new_customers"])
            ),
        )
        result = decide(
            db,
            db.get(User, buyer),
            nid,
            request(db, nid),
            purchase_source=SyntheticCommerce(0, wrong_scope=True),
        )
        assert "introductory_pricing" not in result["decision"]["reasons"]
        record = db.get(DecisionRecord, UUID(result["decision_id"]))
        assert (
            record.audit["purchase_history"]["unavailable_reason"] == "scope_mismatch"
        )


def test_provenance_refresh_does_not_reset_concessions_and_replay_skips_adapter(chat):
    factory, _, buyer, _, _, nid = chat
    source = SyntheticCommerce(2)
    with factory.begin() as db:
        user = db.get(User, buyer)
        first = decide(
            db,
            user,
            nid,
            request(db, nid, bid_total_minor=80000),
            purchase_source=source,
        )
        moved = decide(
            db,
            user,
            nid,
            request(db, nid, bid_total_minor=82000),
            purchase_source=source,
        )
        assert moved["decision"]["total_minor"] < first["decision"]["total_minor"]
        source.revision = "synthetic-2"
        body = request(db, nid, bid_total_minor=82000)
        current = decide(db, user, nid, body, purchase_source=source)
        assert current["decision"]["total_minor"] == moved["decision"]["total_minor"]
        calls = source.calls
        assert decide(db, user, nid, body, purchase_source=source) == current
        assert source.calls == calls


def test_ledger_failure_cannot_record_a_partial_decision(chat):
    factory, _, buyer, _, _, nid = chat

    class Broken:
        def read(self, db, scope, *, as_of):
            raise RuntimeError("synthetic ledger failure")

    with factory.begin() as db:
        before = db.scalar(
            select(func.count())
            .select_from(DecisionRecord)
            .where(DecisionRecord.negotiation_id == nid)
        )
        body = request(db, nid)
        with pytest.raises(RuntimeError):
            decide(db, db.get(User, buyer), nid, body, purchase_source=Broken())
        assert request(db, nid).expected_epoch == body.expected_epoch
        assert (
            db.scalar(
                select(func.count())
                .select_from(DecisionRecord)
                .where(DecisionRecord.negotiation_id == nid)
            )
            == before
        )
