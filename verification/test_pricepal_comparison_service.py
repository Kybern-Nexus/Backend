"""Internal comparison integration against real serialized negotiation commands."""

# ruff: noqa: F811
from uuid import UUID, uuid4
import pytest
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_pricepal_service import request
from api.modules.pricepal.comparisons import Comparison
from api.modules.pricepal.service import decide
from api.modules.pricepal.models import DecisionRecord
from api.v1.app.user.models.user_model import User

pytestmark = pytest.mark.integration


class SyntheticPublicSource:
    def __init__(self, verified=True):
        self.verified = verified
        self.revision = "synthetic-public-1"
        self.calls = 0

    def read(self, db, scope, *, as_of):
        self.calls += 1
        return Comparison(
            scope,
            uuid4(),
            uuid4(),
            uuid4(),
            90000,
            as_of,
            self.revision,
            True,
            self.verified,
            True,
            True,
            True,
        )


def test_unverified_listing_cannot_change_counter_and_verified_context_stays_private(
    chat,
):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        first = decide(db, user, nid, request(db, nid))
        unchecked = decide(
            db,
            user,
            nid,
            request(db, nid),
            comparison_source=SyntheticPublicSource(False),
        )
        assert first["decision"] == unchecked["decision"]
        checked = decide(
            db, user, nid, request(db, nid), comparison_source=SyntheticPublicSource()
        )
        assert checked["decision"]["total_minor"] < first["decision"]["total_minor"]
        assert checked["decision"]["total_minor"] >= 80000
        assert "market_context" in checked["decision"]["reasons"]
        assert "verified_comparison" not in checked and "90000" not in str(
            checked["decision"]
        )
        row = db.get(DecisionRecord, UUID(checked["decision_id"]))
        assert row.audit["verified_comparison"]["revision"] == "synthetic-public-1"
        assert row.audit["verified_comparison"]["pricing_eligible"]


def test_comparison_revision_refresh_does_not_reset_memory_and_retry_skips_source(chat):
    factory, _, buyer, _, _, nid = chat
    source = SyntheticPublicSource()
    with factory.begin() as db:
        user = db.get(User, buyer)
        first = decide(
            db,
            user,
            nid,
            request(db, nid, bid_total_minor=81000),
            comparison_source=source,
        )
        moved = decide(
            db,
            user,
            nid,
            request(db, nid, bid_total_minor=83000),
            comparison_source=source,
        )
        assert moved["decision"]["total_minor"] < first["decision"]["total_minor"]
        source.revision = "synthetic-public-2"
        body = request(db, nid, bid_total_minor=83000)
        refreshed = decide(db, user, nid, body, comparison_source=source)
        assert refreshed["decision"]["total_minor"] == moved["decision"]["total_minor"]
        calls = source.calls
        assert decide(db, user, nid, body, comparison_source=source) == refreshed
        assert source.calls == calls


def test_source_failure_precedes_epoch_change(chat):
    factory, _, buyer, _, _, nid = chat

    class Broken:
        def read(self, db, scope, *, as_of):
            raise RuntimeError("synthetic catalog failure")

    with factory.begin() as db:
        body = request(db, nid)
        with pytest.raises(RuntimeError):
            decide(db, db.get(User, buyer), nid, body, comparison_source=Broken())
        assert request(db, nid).expected_epoch == body.expected_epoch
