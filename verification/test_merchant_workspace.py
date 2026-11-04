"""Merchant dashboard totals cover the whole store, not one inventory page."""

# ruff: noqa: F401,F811
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from verification.test_catalog import catalog, seeded, identity, work
from api.modules.merchant_workspace.catalog import summary
from api.modules.catalog import service, schemas
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType

pytestmark = pytest.mark.integration


def test_whole_store_counts_exact_stock_and_archive_scope(catalog):
    factory, actor, _ = catalog
    pid, vid, uid = seeded(catalog)
    with factory.begin() as db:
        original = db.get(CatalogProduct, pid)
        template = {
            c.name: getattr(original, c.name)
            for c in CatalogProduct.__table__.columns
            if c.name not in ["id", "created_at", "updated_at", "state", "name"]
        }
        db.add_all(
            [
                CatalogProduct(
                    **template, id=uuid4(), name=f"Synthetic draft {i}", state="draft"
                )
                for i in range(105)
            ]
        )
        service.move_stock(
            db,
            db.get(User, actor),
            vid,
            schemas.MovementCreate(
                command_id=uuid4(),
                unit_id=uid,
                kind="damage",
                quantity="9.5",
                reason="Synthetic damaged stock",
            ),
        )
    with factory.begin() as db:
        user = db.get(User, actor)
        result = summary(db, user)
        assert (
            result["total"] == 106
            and result["drafts"] == 105
            and result["published"] == 1
        )
        assert result["low_stock_count"] == 1
        assert result["low_stock_preview"][0]["availableCount"] == "0.5"
        assert result["low_stock_preview"][0]["baseUnit"] == "kg"
        assert "private_minimum" not in str(result)
        db.get(CatalogVariant, vid).active = False
        db.flush()
        assert summary(db, user)["low_stock_count"] == 0
        db.get(CatalogVariant, vid).active = True
        db.get(CatalogProduct, pid).state = "archived"
        db.flush()
        result = summary(db, user)
        assert (
            result["total"] == 105
            and result["archived"] == 1
            and result["low_stock_count"] == 0
        )


def test_workspace_never_accepts_a_foreign_owner(catalog):
    factory, actor, _ = catalog
    seeded(catalog)
    with factory() as db:
        for user, status in [
            (SimpleNamespace(id=actor, role=RoleType.BUYER), 403),
            (SimpleNamespace(id=uuid4(), role=RoleType.MERCHANT), 404),
        ]:
            with pytest.raises(HTTPException) as exc:
                summary(db, user)
            assert exc.value.status_code == status


def test_catalog_workspace_http_requires_session_and_private_cache(catalog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.infrastructure.identity import sessions
    from api.v1.database.db import get_db
    from api.v1.utils.config import settings
    from api.modules.merchant_workspace.http import router

    factory, actor, _ = catalog
    seeded(catalog)
    app = FastAPI()
    app.include_router(router)

    def database():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = database
    with factory.begin() as db:
        pair = sessions.create(db, db.get(User, actor), settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/merchant/workspace/catalog").status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        response = client.get("/api/v1/merchant/workspace/catalog")
        assert response.status_code == 200 and response.json()["total"] == 1
        assert "no-store" in response.headers["cache-control"]
        assert "Cookie" in response.headers["vary"]
        response = client.get("/api/v1/merchant/workspace/operations")
        assert response.status_code == 200 and response.json()["total_minor"] == "0"
        assert "no-store" in response.headers["cache-control"]
        assert "Cookie" in response.headers["vary"]
        assert (
            client.get("/api/v1/merchant/workspace/operations?days=2").status_code
            == 422
        )


from datetime import timedelta
from sqlalchemy import select
from verification.test_commerce_ledger import (
    funded,
    scenario,
    prepared,
    buyer_cart,
    chat,
)
from api.modules.merchant_workspace import operations
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.shipment_models import OrderFulfilment


def test_operations_uses_paid_ledger_and_store_calendar(funded):
    ctx, order, _, _, item_id = funded
    with ctx[0]() as db:
        user = db.get(User, ctx[1])
        item = db.get(LedgerItem, item_id)
        physical = db.scalar(
            select(OrderFulfilment).where(OrderFulfilment.order_id == item.order_id)
        )
        now = physical.paid_at + timedelta(seconds=1)
        result = operations.summary(db, user, now=now)
        assert result["total_minor"] == str(item.paid_merchandise_minor)
        assert result["average_minor"] == result["total_minor"]
        assert result["order_count"] == 1
        assert len(result["series"]) == 7
        assert (
            sum(int(day["total_minor"]) for day in result["series"])
            == item.paid_merchandise_minor
        )
        assert result["top_lines"][0]["reference"] == order["reference"]
        assert result["queues"] == {
            "awaiting_fulfilment": 1,
            "in_progress": 0,
            "disputed": 0,
        }
        assert (
            operations.summary(db, user, now=now + timedelta(days=31))["total_minor"]
            == "0"
        )
        with pytest.raises(HTTPException) as exc:
            operations.summary(db, user, days=2)
        assert exc.value.status_code == 422


def test_operations_excludes_unpaid_checkout(scenario):
    ctx, _ = scenario
    with ctx[0]() as db:
        result = operations.summary(db, db.get(User, ctx[1]))
        assert result["total_minor"] == "0" and result["order_count"] == 0
        assert result["top_lines"] == []
        assert result["queues"]["awaiting_fulfilment"] == 0


from verification.test_receipt_confirmation import received


def test_verified_handover_leaves_work_queue_but_preserves_gross_sales(received):
    ctx = received.ctx
    with ctx[0]() as db:
        result = operations.summary(db, db.get(User, ctx[1]))
        assert result["queues"]["awaiting_fulfilment"] == 0
        assert result["queues"]["in_progress"] == 0
        assert result["order_count"] == 1
        assert int(result["total_minor"]) > 0


from uuid import UUID
from verification.test_fulfilment_lifecycle import perform, ready
from api.modules.conversations import service as conversations
from api.modules.conversations.schemas import ReviewRequest


def test_deadlines_follow_buyer_accepted_extension_and_readiness(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        original = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    now = original + timedelta(seconds=1)

    def read(at):
        with ctx[0]() as db:
            return operations.summary(db, db.get(User, ctx[1]), now=at)["attention"]

    assert read(now)["overdue_count"] == 1
    until = now + timedelta(days=2)
    perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=now,
        until=until,
        reason="Synthetic packing delay",
    )
    assert read(now)["deadlines"][0]["due_at"] == original
    perform(funded, "extension_decision", now=now, accept=True)
    result = read(now)
    assert result["overdue_count"] == 0 and result["deadlines"][0]["due_at"] == until


def test_ready_stops_prep_clock_and_notice_starts_collection(funded):
    ctx, *_ = funded
    ready(funded)
    with ctx[0]() as db:
        assert (
            operations.summary(db, db.get(User, ctx[1]))["attention"]["deadlines"] == []
        )
    tracking = perform(funded, "notice")["tracking"]
    with ctx[0]() as db:
        result = operations.summary(db, db.get(User, ctx[1]))["attention"]
        assert result["deadlines"][0]["kind"] == "collection"
        assert result["deadlines"][0]["due_at"] == tracking["collection_deadline"]


def test_marts_review_preview_is_owned_named_and_tracks_decision(chat):
    from api.modules.conversations.models import NegotiationSession
    from api.modules.conversations.schemas import ReviewDecision

    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        neg = db.get(NegotiationSession, nid)
        row = conversations.request_review(
            db,
            db.get(User, buyer),
            nid,
            ReviewRequest(expected_epoch=neg.epoch, consent_to_wait=True),
        )
        review_id = row.id
    with factory.begin() as db:
        user = db.get(User, seller)
        result = operations.summary(db, user)
        assert result["marts"]["pending_seller_decisions"] == 1
        assert result["marts"]["open_assistant_sessions"] == 1
        preview = result["attention"]["seller_reviews"][0]
        assert preview["buyer_name"] == "Synthetic Buyer" and preview["product_name"]
        assert "ciphertext" not in str(result) and "private_minimum" not in str(result)
        conversations.decide_review(
            db,
            user,
            review_id,
            ReviewDecision(
                expected_epoch=db.get(NegotiationSession, nid).epoch,
                decision="decline",
                confirmed=True,
            ),
        )
        assert operations.summary(db, user)["marts"]["pending_seller_decisions"] == 0
        with pytest.raises(HTTPException) as exc:
            operations.summary(db, SimpleNamespace(id=uuid4(), role=RoleType.MERCHANT))
        assert exc.value.status_code == 404


from verification.test_refund_contracts import refund_scope, prepare, fact
from api.modules.commerce import refund_execution


def test_settled_dispute_leaves_dispute_queue_without_hiding_gross_sale(refund_scope):
    funded_scope = refund_scope[0]
    ctx = funded_scope[0]

    def read():
        with ctx[0]() as db:
            return operations.summary(db, db.get(User, ctx[1]))

    before = read()
    assert before["queues"]["disputed"] == 1
    ident, _ = prepare(refund_scope)
    with ctx[0].begin() as db:
        refund_execution.claim(db, ident)
    with ctx[0].begin() as db:
        refund_execution.observe(db, ident, fact(refund_scope, ident))
    after = read()
    assert after["queues"]["disputed"] == 0
    assert after["queues"]["awaiting_fulfilment"] == 1  # remaining paid quantity
    assert after["total_minor"] == before["total_minor"]
