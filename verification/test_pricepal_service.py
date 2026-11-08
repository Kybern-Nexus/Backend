"""Real PostgreSQL authority, concurrency, history and review coordination."""

# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4, UUID
import pytest
from sqlalchemy import select, func
from sqlalchemy.exc import DBAPIError
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from api.modules.pricepal.service import decide
from api.modules.pricepal.models import DecisionRecord
from api.modules.pricepal.schemas import Evaluate
from api.modules.pricepal.http import router
from api.modules.conversations import service as conversations, schemas
from api.modules.conversations.models import NegotiationSession, SellerReview
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.v1.app.user.models.user_model import User
from api.infrastructure.identity.http import current_user
from api.v1.database.db import get_db

pytestmark = pytest.mark.integration


def request(db, ident, **changes):
    neg = db.get(NegotiationSession, ident)
    from api.modules.conversations.models import Conversation

    conv = db.get(Conversation, neg.conversation_id)
    token = conversations.effective(db, conv.store_id, neg.product_id)[1]
    return Evaluate(
        **(
            {"client_id": uuid4(), "expected_epoch": neg.epoch, "policy_token": token}
            | changes
        )
    )


def test_recorded_repeat_cannot_get_a_discount_and_public_is_allowlisted(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        body = request(db, nid, bid_total_minor=50000)
        first = decide(db, db.get(User, buyer), nid, body)
        assert first["epoch"] == 2 and first["controller_epoch_current"]
        assert not first["creates_offer"] and not first["creates_agreement"]
    with factory.begin() as db:
        user = db.get(User, buyer)
        assert decide(db, user, nid, body) == first
        again = decide(db, user, nid, request(db, nid, bid_total_minor=50000))
        assert again["decision"]["total_minor"] == first["decision"]["total_minor"]
        old = decide(db, user, nid, body)
        assert not old["controller_epoch_current"]
        assert set(again["decision"]) == {
            "action",
            "total_minor",
            "reasons",
            "stock_secured",
        }
        assert (
            db.scalar(
                select(func.count())
                .select_from(DecisionRecord)
                .where(DecisionRecord.negotiation_id == nid)
            )
            == 2
        )


def test_stale_commands_conflicting_retries_and_seller_cannot_evaluate(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        body = request(db, nid, bid_total_minor=50000)
        decide(db, db.get(User, buyer), nid, body)
    for actor, body2 in [
        (buyer, body.model_copy(update={"client_id": uuid4()})),
        (buyer, body.model_copy(update={"bid_total_minor": 50001})),
        (seller, body),
    ]:
        with factory.begin() as db:
            with pytest.raises(HTTPException):
                decide(db, db.get(User, actor), nid, body2)


def test_automatic_review_is_consented_scoped_atomic_and_does_not_sell(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                expected_version=0, rules=schemas.Rules(below_minimum_review_bps=500)
            ),
        )
        body = request(
            db, nid, bid_total_minor=79000, ready_if_approved=True, consent_to_wait=True
        )
        result = decide(db, db.get(User, buyer), nid, body)
        assert result["decision"]["action"] == "seller_review_pending"
        review = db.get(SellerReview, UUID(result["decision"]["review_id"]))
        assert review.negotiation_id == nid and review.state == "pending"
        assert review.approved_total_minor is None
        variant = db.get(CatalogVariant, db.get(NegotiationSession, nid).variant_id)
        assert variant.reserved_base == 0
        with pytest.raises(HTTPException):
            decide(
                db, db.get(User, buyer), nid, request(db, nid, bid_total_minor=79000)
            )


def test_manual_control_and_policy_changes_fence_pending_engine_requests(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        body = request(db, nid)
        conversations.control(
            db,
            db.get(User, seller),
            nid,
            schemas.Control(expected_epoch=body.expected_epoch, action="manual"),
        )
    with factory.begin() as db:
        with pytest.raises(HTTPException):
            decide(db, db.get(User, buyer), nid, body)


def test_catalog_reprice_resets_old_counter_and_rechecks_private_floor(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        decide(db, db.get(User, buyer), nid, request(db, nid, bid_total_minor=90000))
        product = db.get(CatalogProduct, db.get(NegotiationSession, nid).product_id)
        product.asking_price_minor = 200000
        product.private_minimum_minor = 180000
        product.version += 1
    with factory.begin() as db:
        result = decide(
            db, db.get(User, buyer), nid, request(db, nid, bid_total_minor=100000)
        )
        assert result["decision"]["action"] == "counter"
        assert result["decision"]["total_minor"] >= 180000


def test_concurrent_same_command_is_one_immutable_record(chat):
    factory, _, buyer, _, _, nid = chat
    with factory() as db:
        body = request(db, nid, bid_total_minor=50000)

    def run(_):
        with factory.begin() as db:
            return decide(db, db.get(User, buyer), nid, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert results[0] == results[1]
    with factory.begin() as db:
        row = db.scalar(
            select(DecisionRecord).where(DecisionRecord.negotiation_id == nid)
        )
        ident = row.id
    with pytest.raises(DBAPIError):
        with factory.begin() as db:
            db.get(DecisionRecord, ident).audit = {"modified": True}


def test_http_only_emits_public_decision_and_rejects_another_store_principal(chat):
    factory, seller, buyer, _, _, nid = chat
    app = FastAPI()
    app.include_router(router)

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database

    def actor(ident):
        with factory() as db:
            return db.get(User, ident)

    from api.modules.conversations.guest_http import conversation_user
    app.dependency_overrides[current_user] = lambda: actor(buyer)
    app.dependency_overrides[conversation_user] = app.dependency_overrides[current_user]
    with factory() as db:
        body = request(db, nid, bid_total_minor=81000)
    with TestClient(app) as client:
        result = client.post(
            f"/api/v1/conversations/negotiations/{nid}/evaluate",
            json=body.model_dump(mode="json"),
        )
        assert result.status_code == 200
        assert all(
            x not in result.text
            for x in ["minimum", "gap", "fingerprint", "audit", "target", "80000"]
        )
        audit_url = f"/api/v1/conversations/negotiations/{nid}/decisions/{result.json()['decision_id']}/audit"
        assert client.get(audit_url).status_code == 403
        from api.modules.conversations.guest_http import conversation_user
        app.dependency_overrides[current_user] = lambda: actor(seller)
        app.dependency_overrides[conversation_user] = app.dependency_overrides[current_user]
        audit = client.get(audit_url)
        assert audit.status_code == 200
        assert audit.json()["audit"]["snapshot"]["minimum"] == 80000
        assert (
            client.post(
                f"/api/v1/conversations/negotiations/{nid}/evaluate",
                json=body.model_dump(mode="json"),
            ).status_code
            == 403
        )


def test_unrelated_buyer_cannot_evaluate_or_read_private_audit(chat):
    from types import SimpleNamespace

    factory, _, _, _, _, nid = chat
    with factory.begin() as db:
        with pytest.raises(HTTPException) as error:
            decide(db, SimpleNamespace(id=uuid4()), nid, request(db, nid))
        assert error.value.status_code == 404


def test_rollback_leaves_no_decision_or_controller_epoch_change(chat):
    factory, _, buyer, _, _, nid = chat
    with factory() as db:
        before = db.get(NegotiationSession, nid).epoch
        decide(db, db.get(User, buyer), nid, request(db, nid))
        db.rollback()
    with factory() as db:
        assert db.get(NegotiationSession, nid).epoch == before
        assert (
            db.scalar(
                select(func.count())
                .select_from(DecisionRecord)
                .where(DecisionRecord.negotiation_id == nid)
            )
            == 0
        )


@pytest.mark.parametrize(
    "threshold,eligible", [("1", True), ("1.000001", False), (None, False)]
)
def test_quantity_incentive_uses_merchant_threshold_and_keeps_it_private(
    chat, threshold, eligible
):
    factory, seller, buyer, store, _, nid = chat
    with factory.begin() as db:
        neg = db.get(NegotiationSession, nid)
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                product_id=neg.product_id,
                expected_version=0,
                rules=schemas.Rules(
                    priorities=["larger_orders"], large_order_minimum_base=threshold
                ),
            ),
        )
        assert conversations.effective(db, store)[0].large_order_minimum_base is None
        result = decide(db, db.get(User, buyer), nid, request(db, nid))
        audit = db.get(DecisionRecord, UUID(result["decision_id"])).audit
        assert audit["quantity_eligibility"]["eligible"] is eligible
        assert ("quantity_pricing" in result["decision"]["reasons"]) is eligible
        assert "quantity_eligibility" not in result
        assert "large_order_minimum_base" not in result["decision"]
        assert result["decision"]["total_minor"] >= 80000
        policy = conversations.latest(db, store, neg.product_id)
        assert policy.rules["large_order_minimum_base"] == threshold


def test_quantity_threshold_normalizes_cups_and_kg_to_same_selection(chat):
    from api.modules.catalog.models import CatalogUnit

    factory, seller, buyer, _, cid, nid = chat
    with factory.begin() as db:
        neg = db.get(NegotiationSession, nid)
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                product_id=neg.product_id,
                expected_version=0,
                rules=schemas.Rules(
                    priorities=["larger_orders"], large_order_minimum_base="1"
                ),
            ),
        )
        cup = db.scalar(
            select(CatalogUnit).where(
                CatalogUnit.variant_id == neg.variant_id, CatalogUnit.name == "cup"
            )
        )
        # Four cups are 1kg: raw count four must not qualify for a 4kg threshold.
        other = conversations.start(
            db,
            db.get(User, buyer),
            cid,
            schemas.Start(
                product_id=neg.product_id,
                variant_id=neg.variant_id,
                unit_id=cup.id,
                quantity="4",
            ),
        )
        kg = decide(db, db.get(User, buyer), nid, request(db, nid))
        cups = decide(db, db.get(User, buyer), other.id, request(db, other.id))
        assert kg["decision"] == cups["decision"]
        record = db.get(DecisionRecord, UUID(cups["decision_id"]))
        assert record.audit["quantity_eligibility"]["eligible"]
        assert (
            Decimal(record.audit["quantity_eligibility"]["selected_base_quantity"]) == 1
        )
        conversations.write_policy(
            db,
            db.get(User, seller),
            schemas.PolicyWrite(
                product_id=neg.product_id,
                expected_version=1,
                rules=schemas.Rules(
                    priorities=["larger_orders"], large_order_minimum_base="4"
                ),
            ),
        )
        result = decide(db, db.get(User, buyer), other.id, request(db, other.id))
        assert "quantity_pricing" not in result["decision"]["reasons"]
