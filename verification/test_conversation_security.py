"""Signed-session conversation isolation, model projection and private child denials."""

# ruff: noqa: F811 - shared fixture parameters
import json
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.infrastructure.identity import sessions
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.modules.conversations import schemas, service
from api.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    NegotiationSession,
)
from api.modules.dialogue import context
from api.v1.app.enums.enums import RoleType
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from api.v1.utils.config import settings
from main import app
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401
from verification.test_offers import price_offer

pytestmark = pytest.mark.integration
HERE = "private-this-store-" + uuid4().hex
THERE = "private-other-store-" + uuid4().hex


@pytest.fixture
def scope(chat, monkeypatch):
    factory, seller, buyer, store, cid, nid = chat
    outsiders = []
    tokens = {}
    foreign_cid = None
    foreign_store = uuid4()
    with factory.begin() as db:
        db.get(Store, store).store_name = "Scope shop " + uuid4().hex[:10]
        for label, ident in [("seller", seller), ("buyer", buyer)]:
            tokens[label] = sessions.create(db, db.get(User, ident), settings).access
        for label, role in [
            ("outsider", RoleType.BUYER),
            ("other_seller", RoleType.MERCHANT),
        ]:
            user = User(
                id=uuid4(),
                first_name="Synthetic",
                last_name="Private",
                email=uuid4().hex + "@example.test",
                role=role,
                email_verified=True,
            )
            db.add(user)
            db.flush()
            outsiders.append(user.id)
            tokens[label] = sessions.create(db, user, settings).access
            if label == "other_seller":
                db.add(
                    Store(
                        id=foreign_store,
                        owner_id=user.id,
                        store_name=uuid4().hex,
                        location="Synthetic Akure",
                        address="Synthetic",
                    )
                )
        db.flush()
        other = service.new_relationship(db, db.get(User, buyer), foreign_store)
        foreign_cid = other.id
        service.append(db, other, buyer, "buyer", THERE, client_id=uuid4())
        message = service.post_message(
            db,
            db.get(User, buyer),
            cid,
            schemas.MessageCreate(client_id=uuid4(), text=HERE, negotiation_id=nid),
        )
        fact = service.fact(
            db,
            db.get(User, seller),
            cid,
            schemas.FactCreate(
                source_message_id=message.id, kind="preference", text=HERE
            ),
        )
        service.confirm_fact(db, db.get(User, buyer), fact.id)
        offer, _ = price_offer(db, buyer, nid)
        ids = {
            "conversation": cid,
            "negotiation": nid,
            "message": message.id,
            "fact": fact.id,
            "offer": UUID(offer["id"]),
            "other_conversation": foreign_cid,
            "store": store,
            "other_store": foreign_store,
        }

    def database():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    client = TestClient(app)
    try:
        yield factory, client, ids, tokens, buyer
    finally:
        client.close()
        with factory.begin() as db:
            sessions_query = db.query(BrowserSession.id).filter(
                BrowserSession.user_id.in_([seller, buyer, *outsiders])
            )
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id.in_(sessions_query)
                )
            )
            db.execute(
                delete(BrowserSession).where(
                    BrowserSession.user_id.in_([seller, buyer, *outsiders])
                )
            )
            db.execute(delete(Conversation).where(Conversation.id == foreign_cid))
            db.execute(delete(Store).where(Store.id == foreign_store))
            db.execute(delete(User).where(User.id.in_(outsiders)))


def headers(token):
    return {"Cookie": sessions.cookie_names(settings)["access"] + "=" + token}


def csrf_headers(client, token):
    result = client.get("/api/v1/auth/csrf", headers=headers(token))
    assert result.status_code == 200
    return dict(
        headers(token),
        **{
            "X-CSRF-Token": result.json()["csrf_token"],
            "Origin": settings.CORS_ORIGINS[0],
        },
    )


def private_response(result):
    assert result.headers["cache-control"] == "no-store, private"
    assert {"cookie", "origin"} <= {
        x.strip().lower() for x in result.headers["vary"].split(",")
    }


@pytest.mark.parametrize("principal", ["buyer", "seller"])
def test_participants_read_only_their_store_thread_and_model_projection(
    scope, principal
):
    factory, client, ids, tokens, buyer = scope
    result = client.get(
        "/api/v1/conversations/" + str(ids["conversation"]),
        headers=headers(tokens[principal]),
    )
    assert result.status_code == 200
    private_response(result)
    body = json.dumps(result.json())
    assert HERE in body and THERE not in body
    assert not any(key in body for key in ["private_minimum_minor", '"audit"'])
    for token in tokens.values():
        assert token not in body
    with factory() as db:
        assert HERE not in db.get(ConversationMessage, ids["message"]).ciphertext
        prepared = context.prepare(
            db, db.get(User, buyer), ids["negotiation"], ids["message"]
        )
        projection = prepared.context.model_dump_json()
        assert HERE in projection and THERE not in projection
        assert "private_minimum" not in projection
        assert not any(str(ident) in projection for ident in ids.values())
    # The same buyer really has another store relationship; it stays separate.
    other = client.get(
        "/api/v1/conversations/" + str(ids["other_conversation"]),
        headers=headers(tokens["buyer"]),
    )
    assert other.status_code == 200
    assert THERE in other.text and HERE not in other.text


@pytest.mark.parametrize("principal", ["outsider", "other_seller"])
def test_nonparticipants_get_no_thread_or_negotiation_history(scope, principal):
    _, client, ids, tokens, _ = scope
    for template, ident in [
        ("/api/v1/conversations/{}", ids["conversation"]),
        ("/api/v1/conversations/{}/facts", ids["conversation"]),
        ("/api/v1/conversations/negotiations/{}/offers", ids["negotiation"]),
    ]:
        real = client.get(template.format(ident), headers=headers(tokens[principal]))
        missing = client.get(
            template.format(uuid4()), headers=headers(tokens[principal])
        )
        assert real.status_code == missing.status_code == 404
        assert real.json() == missing.json()
        private_response(real)
        assert HERE not in real.text and THERE not in real.text


@pytest.mark.parametrize("principal", ["outsider", "other_seller"])
def test_foreign_offer_fact_and_review_commands_do_not_reveal_existence(
    scope, principal
):
    factory, client, ids, tokens, buyer = scope
    with factory.begin() as db:
        neg = db.get(NegotiationSession, ids["negotiation"])
        review = service.request_review(
            db,
            db.get(User, buyer),
            neg.id,
            schemas.ReviewRequest(expected_epoch=neg.epoch, consent_to_wait=True),
        )
        review_id, epoch = review.id, neg.epoch
    h = csrf_headers(client, tokens[principal])
    commands = [
        ("/api/v1/conversations/offers/{}/summary", ids["offer"], {}),
        ("/api/v1/conversations/facts/{}/confirm", ids["fact"], {}),
        (
            "/api/v1/conversations/reviews/{}/decision",
            review_id,
            {"expected_epoch": epoch, "decision": "decline", "confirmed": True},
        ),
    ]
    for template, ident, body in commands:
        real = client.post(template.format(ident), headers=h, json=body)
        missing = client.post(template.format(uuid4()), headers=h, json=body)
        assert real.status_code == missing.status_code == 404
        assert real.json() == missing.json()
        private_response(real)
        assert HERE not in real.text and THERE not in real.text
    real = client.delete(
        f"/api/v1/conversations/reviews/{review_id}?expected_epoch={epoch}", headers=h
    )
    missing = client.delete(
        f"/api/v1/conversations/reviews/{uuid4()}?expected_epoch={epoch}", headers=h
    )
    assert real.status_code == missing.status_code == 404
    assert real.json() == missing.json()
    private_response(real)
    from api.modules.conversations.models import ContextFact, SellerReview

    with factory() as db:
        assert db.get(SellerReview, review_id).state == "pending"
        assert db.get(ContextFact, ids["fact"]).confirmed_by == buyer


def test_store_assistant_scope_rejects_another_store_context(scope):
    factory, _, ids, _, _ = scope
    from fastapi import HTTPException

    with factory() as db:
        neg = db.get(NegotiationSession, ids["negotiation"])
        _, policy = service.effective(db, ids["store"], neg.product_id)
        with pytest.raises(HTTPException) as error:
            service.assistant_context(
                db,
                store_id=ids["other_store"],
                conversation_id=ids["conversation"],
                negotiation_id=neg.id,
                epoch=neg.epoch,
                policy_token=policy,
            )
        assert error.value.status_code == 404
