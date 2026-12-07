"""Real store-scoped context and authority fencing; no AI/provider calls."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
    utcnow,
)
from api.modules.conversations import schemas as schema
from api.modules.conversations import service as s
from api.modules.conversations.crypto import binding, open_text, seal
from api.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    PolicyVersion,
    SellerReview,
)
from api.modules.conversations.models import (
    NegotiationSession as Negotiation,
)
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.test_broker_delivery import broker  # noqa: F401
from verification.test_browser_sessions import identity  # noqa: F401
from verification.test_catalog import catalog, seeded  # noqa: F401
from verification.test_durable_jobs import work  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture
def chat(catalog):
    factory, seller, store = catalog
    buyer = uuid4()
    product, variant, unit = seeded(catalog)
    with factory.begin() as db:
        db.add(
            User(
                id=buyer,
                email=f"{buyer}@example.test",
                first_name="Synthetic",
                last_name="Buyer",
                role=RoleType.BUYER,
                email_verified=True,
            )
        )
        db.flush()
        conv = s.new_relationship(db, db.get(User, buyer), store)
        neg = s.start(
            db,
            db.get(User, buyer),
            conv.id,
            schema.Start(
                product_id=product, variant_id=variant, unit_id=unit, quantity="1"
            ),
        )
        cid, nid = conv.id, neg.id
    try:
        yield factory, seller, buyer, store, cid, nid
    finally:
        with factory.begin() as db:
            nids = select(Negotiation.id).where(Negotiation.conversation_id == cid)
            own = list(db.scalars(nids))
            from verification.notification_cleanup import (
                cleanup as cleanup_notifications,
            )

            cleanup_notifications(db, own)
            refs = [str(x) for x in own]
            from api.modules.commerce.reservation_models import StockReservation
            from api.modules.commerce.reservations import release
            from api.modules.offers.models import Agreement

            holds = list(
                db.scalars(
                    select(StockReservation)
                    .join(Agreement)
                    .where(Agreement.negotiation_id.in_(own))
                )
            )
            for hold in holds:
                release(db, hold.id)
                db.delete(hold)
            db.flush()
            events = select(OutboxEvent.id).where(
                OutboxEvent.event_type == "conversations.handback",
                OutboxEvent.refs["negotiation_id"].astext.in_(refs),
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.event_type == "conversations.handback",
                    PersistedDeadline.refs["negotiation_id"].astext.in_(refs),
                )
            )
            db.execute(delete(Conversation).where(Conversation.id == cid))
            db.execute(delete(PolicyVersion).where(PolicyVersion.store_id == store))
            from api.modules.admin.models import AdminUser

            db.execute(delete(AdminUser).where(AdminUser.marketplace_user_id == buyer))
            db.execute(delete(User).where(User.id == buyer))


def test_ongoing_relationship_and_separate_negotiations(chat):
    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        assert s.new_relationship(db, user, store).id == cid
        first = db.get(Negotiation, nid)
        s.control(db, user, nid, schema.Control(expected_epoch=1, action="close"))
        second = s.start(
            db,
            user,
            cid,
            schema.Start(
                product_id=first.product_id,
                variant_id=first.variant_id,
                unit_id=first.unit_id,
                quantity="2",
            ),
        )
        assert second.id != nid and second.conversation_id == cid
        assert db.get(Negotiation, nid).state == "closed"


def test_encryption_idempotency_and_cross_store_isolation(chat):
    factory, seller, buyer, store, cid, nid = chat
    body = schema.MessageCreate(
        client_id=uuid4(), text="Private size preference medium", negotiation_id=nid
    )
    with factory.begin() as db:
        user = db.get(User, buyer)
        first = s.post_message(db, user, cid, body)
        assert (
            body.text not in first.ciphertext
            and s.message_dict(db.get(Conversation, cid), first)["text"] == body.text
        )
        assert s.post_message(db, user, cid, body).id == first.id
        with pytest.raises(HTTPException):
            s.post_message(db, user, cid, body.model_copy(update={"text": "Different"}))
        with pytest.raises(HTTPException) as denied:
            s.access(db, SimpleNamespace(id=uuid4()), cid)
        assert denied.value.status_code == 404
        conv = db.get(Conversation, cid)
        with pytest.raises(HTTPException):
            open_text(
                first.ciphertext,
                binding(
                    SimpleNamespace(store_id=uuid4(), buyer_id=buyer, id=cid),
                    first.id,
                    "message:buyer",
                    buyer,
                ),
            )


def test_messages_do_not_authorize_seller_exceptions_and_facts_have_speaker(chat):
    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        seller_user = db.get(User, seller)
        buyer_user = db.get(User, buyer)
        row = s.post_message(
            db,
            seller_user,
            cid,
            schema.MessageCreate(
                client_id=uuid4(),
                text="I might do 5000 if you buy more",
                negotiation_id=nid,
                expected_epoch=1,
            ),
        )
        assert not list(db.scalars(select(SellerReview)))
        fact = s.fact(
            db,
            buyer_user,
            cid,
            schema.FactCreate(
                source_message_id=row.id,
                kind="reported_claim",
                text="Conditional seller statement",
            ),
        )
        assert fact.confirmed_by is None
        with pytest.raises(HTTPException):
            s.confirm_fact(db, buyer_user, fact.id)
        s.confirm_fact(db, seller_user, fact.id)
        assert fact.confirmed_by == seller
        assert fact.ciphertext != "Conditional seller statement"


def test_seller_activity_epochs_stale_deadlines_and_manual_hold(chat):
    factory, seller, buyer, store, cid, nid = chat
    now = utcnow()
    with factory.begin() as db:
        user = db.get(User, seller)
        neg = s.control(
            db, user, nid, schema.Control(expected_epoch=1, action="takeover"), now=now
        )
        old = str(neg.control_token)
        assert neg.epoch == 2 and neg.deadline_id
        # Buyer messages are not seller activity and do not extend its deadline.
        due = db.get(PersistedDeadline, neg.deadline_id).due_at
        s.post_message(
            db,
            db.get(User, buyer),
            cid,
            schema.MessageCreate(
                client_id=uuid4(), text="Are you there?", negotiation_id=nid
            ),
        )
        assert db.get(PersistedDeadline, neg.deadline_id).due_at == due
        s.handback(
            db,
            SimpleNamespace(refs={"negotiation_id": nid, "control_token": old}),
            now=now + timedelta(minutes=9),
        )
        assert neg.controller == "seller"
        s.handback(
            db,
            SimpleNamespace(refs={"negotiation_id": nid, "control_token": old}),
            now=now + timedelta(minutes=11),
        )
        assert neg.controller == "pricepal" and neg.epoch == 3
        s.control(
            db,
            user,
            nid,
            schema.Control(expected_epoch=3, action="manual"),
            now=now + timedelta(minutes=12),
        )
        assert neg.deadline_id is None
        s.handback(
            db,
            SimpleNamespace(refs={"negotiation_id": nid, "control_token": old}),
            now=now + timedelta(days=2),
        )
        assert neg.controller == "manual"
        with pytest.raises(HTTPException):
            s.control(db, user, nid, schema.Control(expected_epoch=1, action="resume"))


def test_policy_defaults_versions_overrides_and_worker_fencing(chat):
    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        neg = db.get(Negotiation, nid)
        rules, token = s.effective(db, store, neg.product_id)
        assert (
            rules.below_minimum_review_bps == 0
            and rules.handback_minutes == 10
            and rules.stock_policy == "payment"
        )
        old_epoch = neg.epoch
        s.write_policy(
            db,
            db.get(User, seller),
            schema.PolicyWrite(
                expected_version=0,
                rules=schema.Rules(
                    automatic_sales=False, priorities=["loyalty", "protect_margin"]
                ),
            ),
        )
        assert neg.epoch > old_epoch
        with pytest.raises(HTTPException):
            s.guard_engine(
                db,
                neg,
                db.get(
                    __import__(
                        "api.v1.app.store.models.store_model", fromlist=["Store"]
                    ).Store,
                    store,
                ),
                epoch=old_epoch,
                policy_token=token,
            )
        assert s.effective(db, store, neg.product_id)[0].automatic_sales is False
        override = s.write_policy(
            db,
            db.get(User, seller),
            schema.PolicyWrite(
                expected_version=0,
                product_id=neg.product_id,
                rules=schema.Rules(automatic_sales=True),
            ),
        )
        assert (
            s.effective(db, store, neg.product_id)[0].automatic_sales is True
            and override.version == 1
        )
        with pytest.raises(HTTPException):
            s.write_policy(
                db,
                db.get(User, seller),
                schema.PolicyWrite(expected_version=0, rules=schema.Rules()),
            )


def test_review_consent_exact_scope_and_seller_only_confirmation(chat):
    factory, seller, buyer, store, cid, nid = chat
    with pytest.raises(ValidationError):
        schema.ReviewRequest(expected_epoch=1, consent_to_wait=False)
    with factory.begin() as db:
        b = db.get(User, buyer)
        m = db.get(User, seller)
        review = s.request_review(
            db, b, nid, schema.ReviewRequest(expected_epoch=1, consent_to_wait=True)
        )
        neg = db.get(Negotiation, nid)
        assert neg.epoch == 2 and s.pending(db, nid)
        decision = schema.ReviewDecision(
            expected_epoch=2,
            decision="approve",
            confirmed=True,
            total_minor=70000,
            conditions="For this exact quantity only",
        )
        with pytest.raises(HTTPException):
            s.decide_review(db, b, review.id, decision)
        row = s.decide_review(db, m, review.id, decision)
        public = s.review_dict(row)
        assert (
            row.state == "approved"
            and row.negotiation_id == nid
            and row.buyer_id == buyer
        )
        assert (
            public["creates_agreement"] is False and public["reserves_stock"] is False
        )
        assert row.expires_at and "private_minimum" not in str(public)
        s.withdraw_review(db, m, review.id, neg.epoch)
        assert row.state == "revoked"


def test_concurrent_relationship_creation_uses_one_thread(chat):
    factory, seller, buyer, store, cid, nid = chat

    def create(_):
        with factory.begin() as db:
            return s.new_relationship(db, db.get(User, buyer), store).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(create, range(2))) == [cid, cid]


def test_encryption_rotation_and_missing_key_fail_closed(monkeypatch):
    import base64
    import json

    text = "private chat canary"
    aad = "test:store:buyer:message"
    previous = seal(text, aad)
    assert seal(text, aad) != previous
    original = json.loads(settings.CONVERSATION_ENCRYPTION_KEYS.get_secret_value())
    original["v2"] = base64.b64encode(b"x" * 32).decode()
    from pydantic import SecretStr

    monkeypatch.setattr(
        settings, "CONVERSATION_ENCRYPTION_KEYS", SecretStr(json.dumps(original))
    )
    monkeypatch.setattr(settings, "CONVERSATION_ACTIVE_KEY_ID", "v2")
    assert open_text(previous, aad) == text
    assert json.loads(seal(text, aad))["key"] == "v2"
    monkeypatch.setattr(settings, "CONVERSATION_ENCRYPTION_KEYS", SecretStr(""))
    with pytest.raises(HTTPException) as denied:
        open_text(previous, aad)
    assert denied.value.status_code == 503 and text not in str(denied.value)


def test_old_orm_objects_cannot_commit_after_seller_takeover(chat):
    from api.v1.app.store.models.store_model import Store

    factory, seller, buyer, store, cid, nid = chat
    with factory() as stale:
        captured = stale.get(Negotiation, nid)
        old_store = stale.get(Store, store)
        _, token = s.effective(stale, store, captured.product_id)
        with factory.begin() as fresh:
            s.control(
                fresh,
                fresh.get(User, seller),
                nid,
                schema.Control(expected_epoch=1, action="manual"),
            )
        with pytest.raises(HTTPException) as denied:
            s.guard_engine(stale, captured, old_store, epoch=1, policy_token=token)
        assert denied.value.status_code == 409


def test_review_blocks_handback_and_resumption_until_withdrawn(chat):
    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        m = db.get(User, seller)
        b = db.get(User, buyer)
        now = utcnow()
        neg = s.control(
            db,
            m,
            nid,
            schema.Control(expected_epoch=1, action="takeover"),
            now=now - timedelta(minutes=11),
        )
        old = str(neg.control_token)
        review = s.request_review(
            db, b, nid, schema.ReviewRequest(expected_epoch=2, consent_to_wait=True)
        )
        s.handback(
            db,
            SimpleNamespace(refs={"negotiation_id": nid, "control_token": old}),
            now=now,
        )
        assert neg.controller == "seller"
        with pytest.raises(HTTPException):
            s.control(db, m, nid, schema.Control(expected_epoch=3, action="resume"))
        s.withdraw_review(db, b, review.id, neg.epoch)
        s.handback(
            db,
            SimpleNamespace(
                refs={"negotiation_id": nid, "control_token": str(neg.control_token)}
            ),
            now=now,
        )
        assert neg.controller == "pricepal"


def test_concurrent_takeover_has_one_winner(chat):
    factory, seller, buyer, store, cid, nid = chat

    def take(_):
        try:
            with factory.begin() as db:
                return s.control(
                    db,
                    db.get(User, seller),
                    nid,
                    schema.Control(expected_epoch=1, action="takeover"),
                ).epoch
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(take, range(2))) == [2, 409]


def test_concurrent_message_retry_is_one_encrypted_message(chat):
    factory, seller, buyer, store, cid, nid = chat
    body = schema.MessageCreate(
        client_id=uuid4(), text="Same command", negotiation_id=nid
    )

    def send(_):
        with factory.begin() as db:
            return s.post_message(db, db.get(User, buyer), cid, body).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(send, range(2)))
        assert ids[0] == ids[1]


def test_suspended_store_blocks_control_but_keeps_participant_history(chat):
    from api.v1.app.enums.enums import StoreStatus
    from api.v1.app.store.models.store_model import Store

    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        neg = s.control(
            db,
            db.get(User, seller),
            nid,
            schema.Control(expected_epoch=1, action="takeover"),
            now=utcnow() - timedelta(minutes=11),
        )
        db.get(Store, store).store_status = StoreStatus.SUSPENDED
        db.flush()
        s.handback(
            db,
            SimpleNamespace(
                refs={"negotiation_id": nid, "control_token": str(neg.control_token)}
            ),
        )
        assert neg.controller == "seller"
        assert s.access(db, db.get(User, buyer), cid)[0].id == cid
        with pytest.raises(HTTPException):
            s.control(
                db,
                db.get(User, seller),
                nid,
                schema.Control(expected_epoch=2, action="resume"),
            )


def test_policies_and_messages_are_immutable_in_database(chat):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        policy = s.write_policy(
            db,
            db.get(User, seller),
            schema.PolicyWrite(expected_version=0, rules=schema.Rules()),
        )
        message = s.post_message(
            db,
            db.get(User, buyer),
            cid,
            schema.MessageCreate(client_id=uuid4(), text="Immutable message"),
        )
        for model, ident, values in [
            (PolicyVersion, policy.id, {"version": 99}),
            (ConversationMessage, message.id, {"ciphertext": "tampered"}),
        ]:
            with pytest.raises(DBAPIError):
                with db.begin_nested():
                    db.execute(update(model).where(model.id == ident).values(**values))


def test_consent_is_boolean_and_untrusted_pricing_fields_are_rejected():
    for value in [False, 1, "true", None]:
        with pytest.raises(ValidationError):
            schema.ReviewRequest(expected_epoch=1, consent_to_wait=value)
    with pytest.raises(ValidationError):
        schema.MessageCreate(client_id=uuid4(), text="offer", private_minimum_minor=1)


def test_private_policy_route_and_conversation_http_scope(chat):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.identity.http import current_user
    from api.modules.conversations.http import router
    from api.v1.database.db import get_db

    factory, seller, buyer, store, cid, nid = chat
    principal = SimpleNamespace(id=buyer, role=RoleType.BUYER)
    app = FastAPI()
    app.include_router(router)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    from api.modules.conversations.guest_http import conversation_user

    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[conversation_user] = app.dependency_overrides[current_user]
    with TestClient(app) as client:
        response = client.get("/api/v1/conversations/" + str(cid))
        assert (
            response.status_code == 200
            and "below_minimum_review_bps" not in response.text
            and "private_minimum_minor" not in response.text
        )
        assert response.json()["store_availability"]["merchant_presence"] == "away"
        detail = response.json()
        assert detail["buyer_name"] == "Synthetic"
        assert detail["negotiations"][0]["product_name"] == "Synthetic rice"
        assert detail["negotiations"][0]["unit_name"]
        listing = client.get("/api/v1/conversations").json()["items"]
        assert listing[0]["store_name"] == detail["store_name"]
        assert listing[0]["buyer_name"] == "Synthetic"
        assert response.json()["store_availability"]["accepting_orders"] is True
        assert client.get("/api/v1/conversations/policies").status_code == 403
        principal.id = uuid4()
        assert client.get("/api/v1/conversations/" + str(cid)).status_code == 404


@pytest.mark.broker
def test_real_worker_reclaims_due_seller_control(chat, broker):
    from api.infrastructure.jobs.service import promote_deadlines, publish_due
    from verification.test_broker_delivery import until

    factory, seller, buyer, store, cid, nid = chat
    _, publisher, start, _, _, _, _ = broker
    with factory.begin() as db:
        s.control(
            db,
            db.get(User, seller),
            nid,
            schema.Control(expected_epoch=1, action="takeover"),
            now=utcnow() - timedelta(minutes=11),
        )
    promote_deadlines(factory)
    publish_due(factory, publisher)
    start()

    def resumed():
        with factory() as db:
            return db.get(Negotiation, nid).controller == "pricepal"

    until(resumed)
    with factory() as db:
        assert db.get(Negotiation, nid).epoch == 3
        assert not any(
            event.status != "completed"
            for event in db.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "conversations.handback",
                    OutboxEvent.refs["negotiation_id"].astext == str(nid),
                )
            )
        )


def test_assistant_context_is_scoped_and_has_no_private_authority(chat):
    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        message = s.post_message(
            db,
            db.get(User, buyer),
            cid,
            schema.MessageCreate(
                client_id=uuid4(), text="My size is medium", negotiation_id=nid
            ),
        )
        fact = s.fact(
            db,
            db.get(User, seller),
            cid,
            schema.FactCreate(
                source_message_id=message.id,
                kind="preference",
                text="Buyer reports medium",
            ),
        )
        s.confirm_fact(db, db.get(User, buyer), fact.id)
        neg = db.get(Negotiation, nid)
        _, token = s.effective(db, store, neg.product_id)
        context = s.assistant_context(
            db,
            store_id=store,
            conversation_id=cid,
            negotiation_id=nid,
            epoch=1,
            policy_token=token,
        )
        assert context["messages"][0]["text"] == "My size is medium"
        assert (
            context["facts"][0]["speaker_confirmed"]
            and not context["facts"][0]["confers_pricing_authority"]
        )
        assert "private_minimum" not in str(context)
        with pytest.raises(HTTPException):
            s.assistant_context(
                db,
                store_id=uuid4(),
                conversation_id=cid,
                negotiation_id=nid,
                epoch=1,
                policy_token=token,
            )


def test_legacy_bargaining_cannot_bypass_new_authority():
    from main import app

    assert not any(
        getattr(route, "path", "").startswith("/api/v1/negotiations")
        for route in app.routes
    )


def test_key_ring_configuration_is_validated_without_exposing_values():
    from api.infrastructure.settings import Settings

    config = settings.model_dump()
    config["CONVERSATION_ENCRYPTION_KEYS"] = '{"v1":"private-invalid-key-canary"}'
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **config)
    assert "private-invalid-key-canary" not in str(error.value)
    config["CONVERSATION_ENCRYPTION_KEYS"] = ""
    config["ENVIRONMENT"] = "production"
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **config)
    assert "conversation encryption" in str(error.value)


def test_negotiation_scope_and_epoch_cannot_be_changed_without_fencing(chat):
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError

    factory, seller, buyer, store, cid, nid = chat
    with factory.begin() as db:
        for values in [{"quantity": 2}, {"controller": "manual"}, {"epoch": 2}]:
            with pytest.raises(DBAPIError):
                with db.begin_nested():
                    db.execute(
                        update(Negotiation)
                        .where(Negotiation.id == nid)
                        .values(**values)
                    )
