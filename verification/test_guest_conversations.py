"""Guest conversation proof, immutable history and verified account carry-over."""

# ruff: noqa: F401,F811
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.identity import guests, sessions
from api.infrastructure.jobs.models import utcnow
from api.modules.conversations import participants, service
from api.modules.conversations.models import (
    Conversation,
    ConversationClaim,
    ConversationMessage,
    ConversationParticipant,
    NegotiationSession,
)
from api.modules.dialogue import context
from api.modules.offers import service as offers
from api.modules.offers.models import Offer
from api.v1.app.user.models.anonymous_user import GUEST_COOKIE, AnonymousSession
from api.v1.app.user.models.user_model import User
from api.v1.utils.passwords import pwd_context
from verification.test_guest_cart_http import (
    buyer_cart,
    catalog,
    chat,
    guest_http,
    identity,
    work,
)

pytestmark = pytest.mark.integration
BASE = "/api/v1/conversations"
PASSWORD = "SyntheticGuestClaimPassword!123"


@pytest.fixture
def browser(guest_http, monkeypatch):
    from api.modules.conversations.http import router
    from api.modules.offers.http import router as offer_routes
    from api.modules.pricepal.http import router as engine
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "PRICEPAL_MODEL_CHAT_ENABLED", False)
    b = guest_http
    c = b["client"]()
    for r in [router, engine, offer_routes]:
        c.app.include_router(r)
    b["principal_ids"] = []
    b["main"] = c
    yield b
    with b["chat"][0].begin() as db:
        ids = list(
            db.scalars(
                select(Conversation.id).where(
                    Conversation.buyer_id.in_(b["principal_ids"])
                )
            )
        )
        from api.modules.commerce.reservation_models import StockReservation
        from api.modules.commerce.reservations import release
        from api.modules.dialogue.models import Invocation, Turn
        from api.modules.offers.models import Agreement

        negs = select(NegotiationSession.id).where(
            NegotiationSession.conversation_id.in_(ids)
        )
        for hold in db.scalars(
            select(StockReservation)
            .join(Agreement)
            .where(Agreement.negotiation_id.in_(negs))
        ):
            release(db, hold.id)
            db.delete(hold)
        db.execute(delete(Invocation).where(Invocation.negotiation_id.in_(negs)))
        db.execute(delete(Turn).where(Turn.negotiation_id.in_(negs)))
        db.flush()
        db.execute(delete(Conversation).where(Conversation.id.in_(ids)))


def opened(b, c=None):
    c = c or b["main"]
    created = b["post"](c, BASE + "/guest-session")
    assert created.status_code == 200, created.text
    pid = UUID(created.json()["participant_id"])
    b["principal_ids"].append(pid)
    result = b["post"](c, BASE, {"store_id": str(b["chat"][3])})
    assert result.status_code == 201, result.text
    cid = result.json()["id"]
    with b["chat"][0]() as db:
        original = db.get(NegotiationSession, b["chat"][5])
        selection = {
            "product_id": str(original.product_id),
            "variant_id": str(original.variant_id),
            "unit_id": str(original.unit_id),
            "quantity": "1",
        }
    result = b["post"](c, f"{BASE}/{cid}/negotiations", selection)
    assert result.status_code == 201, result.text
    return pid, cid, result.json()


def say(b, cid, neg, text="PRIVATE_GUEST_HISTORY_CANARY"):
    result = b["post"](
        b["main"],
        f"{BASE}/{cid}/messages",
        {"client_id": str(uuid4()), "text": text, "negotiation_id": neg["id"]},
    )
    assert result.status_code == 201, result.text
    return result.json()


def login(b, c=None):
    c = c or b["main"]
    with b["chat"][0].begin() as db:
        u = db.get(User, b["chat"][2])
        u.hashed_password = pwd_context.hash(PASSWORD)
        u.email_verified = True
        u.email = str(u.id) + "@example.com"
        email = u.email
    response = b["post"](
        c, "/api/v1/auth/login", {"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response


def test_guest_bargains_without_creating_user_and_isolated_cookie_protects_history(
    browser,
):
    b = browser
    with b["chat"][0]() as db:
        before = db.scalar(select(func.count()).select_from(User))
    _pid, cid, neg = opened(b)
    message = say(b, cid, neg)
    response = b["main"].get(f"{BASE}/{cid}")
    assert response.status_code == 200 and response.json()["is_guest"]
    assert response.json()["messages"][0]["text"] == "PRIVATE_GUEST_HISTORY_CANARY"
    other = b["client"]()
    opened(b, other)
    assert other.get(f"{BASE}/{cid}").status_code == 404
    with b["chat"][0]() as db:
        row = db.get(ConversationMessage, UUID(message["id"]))
        assert "PRIVATE_GUEST_HISTORY_CANARY" not in row.ciphertext
        assert db.scalar(select(func.count()).select_from(User)) == before
    evaluated = b["post"](
        b["main"],
        f"{BASE}/negotiations/{neg['id']}/evaluate",
        {
            "client_id": str(uuid4()),
            "expected_epoch": neg["epoch"],
            "policy_token": neg["policy_token"],
            "bid_total_minor": 850,
        },
    )
    assert evaluated.status_code == 200, evaluated.text
    data = evaluated.json()
    offer = b["post"](
        b["main"],
        f"{BASE}/negotiations/{neg['id']}/offers",
        {
            "client_id": str(uuid4()),
            "expected_epoch": data["epoch"],
            "decision_id": data["decision_id"],
        },
    )
    assert offer.status_code == 201, offer.text
    assert (
        b["post"](b["main"], f"{BASE}/offers/{offer.json()['id']}/summary").status_code
        == 401
    )


def test_verified_login_claim_preserves_ciphertext_and_unifies_existing_store_thread(
    browser,
):
    b = browser
    pid, cid, neg = opened(b)
    mid = say(b, cid, neg)["id"]
    token = b["main"].cookies[GUEST_COOKIE]
    with b["chat"][0]() as db:
        cipher = db.get(ConversationMessage, UUID(mid)).ciphertext
        prepared = context.prepare(
            db, SimpleNamespace(id=pid), UUID(neg["id"]), UUID(mid)
        )
    login(b)
    with b["chat"][0]() as db:
        assert db.get(ConversationParticipant, pid).user_id == b["chat"][2]
        assert db.get(ConversationClaim, pid).user_id == b["chat"][2]
        assert db.get(ConversationMessage, UUID(mid)).ciphertext == cipher
        assert db.get(Conversation, UUID(cid)).buyer_id == pid
        with pytest.raises(HTTPException):
            context.revalidate(db, db.get(User, b["chat"][2]), prepared)
    listed = b["main"].get(BASE).json()["items"]
    same = [x for x in listed if x["store_id"] == str(b["chat"][3])]
    assert len(same) == 1
    root = same[0]["id"]
    history = b["main"].get(f"{BASE}/{root}").json()
    assert history["is_guest"] is False
    assert any(
        m["id"] == mid and m["text"] == "PRIVATE_GUEST_HISTORY_CANARY"
        for m in history["messages"]
    )
    refreshed = next(n for n in history["negotiations"] if n["id"] == neg["id"])
    result = b["post"](
        b["main"],
        f"{BASE}/{root}/messages",
        {
            "client_id": str(uuid4()),
            "text": "After signing in",
            "negotiation_id": refreshed["id"],
        },
    )
    assert result.status_code == 201, result.text
    old = b["client"]()
    old.cookies.set(GUEST_COOKIE, token)
    assert old.get(f"{BASE}/{cid}").status_code == 409
    assert (
        b["post"](
            old,
            "/api/v1/auth/login",
            {"email": "unknown@example.com", "password": PASSWORD},
        ).status_code
        == 401
    )


def test_expired_guest_and_invalid_account_cookie_fail_closed(browser):
    b = browser
    pid, cid, _neg = opened(b)
    with b["chat"][0].begin() as db:
        db.get(AnonymousSession, pid).expires_at = utcnow() - timedelta(seconds=1)
    assert b["main"].get(f"{BASE}/{cid}").status_code == 409
    with b["chat"][0]() as db:
        assert participants.active(db, pid) is False
    other = b["client"]()
    opened(b, other)
    from api.v1.utils.config import settings

    other.cookies.set(sessions.cookie_names(settings)["access"], "invalid")
    assert other.get(BASE).status_code == 401


def test_guest_writes_require_csrf_and_verified_cookie(browser):
    b = browser
    _pid, cid, _neg = opened(b)
    assert (
        b["main"]
        .post(
            f"{BASE}/{cid}/messages",
            json={"client_id": str(uuid4()), "text": "no csrf"},
        )
        .status_code
        == 403
    )
    outsider = b["client"]()
    assert outsider.get(f"{BASE}/{cid}").status_code == 409
    with b["chat"][0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ConversationMessage)
                .where(ConversationMessage.conversation_id == UUID(cid))
            )
            == 0
        )


def test_claim_and_participant_ownership_are_immutable(browser):
    b = browser
    pid, _cid, _neg = opened(b)
    login(b)
    with b["chat"][0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(ConversationParticipant)
                .where(ConversationParticipant.id == pid)
                .values(user_id=b["chat"][1])
            )
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                delete(ConversationClaim).where(ConversationClaim.participant_id == pid)
            )
        with pytest.raises(DBAPIError), db.begin_nested():
            db.add(ConversationParticipant(id=uuid4()))
            db.flush()


def make_offer(b, neg):
    data = b["post"](
        b["main"],
        f"{BASE}/negotiations/{neg['id']}/evaluate",
        {
            "client_id": str(uuid4()),
            "expected_epoch": neg["epoch"],
            "policy_token": neg["policy_token"],
            "bid_total_minor": 850,
        },
    )
    assert data.status_code == 200, data.text
    data = data.json()
    result = b["post"](
        b["main"],
        f"{BASE}/negotiations/{neg['id']}/offers",
        {
            "client_id": str(uuid4()),
            "expected_epoch": data["epoch"],
            "decision_id": data["decision_id"],
        },
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_guest_offer_survives_login_and_registered_acceptance_reserves_once(browser):
    from api.modules.commerce.reservation_models import StockReservation
    from api.modules.conversations.schemas import PolicyWrite, Rules
    from api.modules.offers.models import Agreement

    b = browser
    with b["chat"][0].begin() as db:
        service.write_policy(
            db,
            db.get(User, b["chat"][1]),
            PolicyWrite(
                expected_version=0, rules=Rules(stock_policy="agreement_reservation")
            ),
        )
    _pid, _cid, neg = opened(b)
    offer = make_offer(b, neg)
    login(b)
    assert (
        b["main"]
        .get(f"{BASE}/negotiations/{neg['id']}/offers")
        .json()["items"][0]["status"]
        == "active"
    )
    summary = b["post"](b["main"], f"{BASE}/offers/{offer['id']}/summary")
    assert summary.status_code == 200, summary.text
    acceptance = {
        "summary_token": summary.json()["summary_token"],
        "confirmed": True,
        "delivery_terms_acknowledged": True,
    }
    first = b["post"](b["main"], f"{BASE}/offers/{offer['id']}/accept", acceptance)
    assert first.status_code == 200, first.text
    assert first.json()["stock_secured"]
    assert (
        b["post"](b["main"], f"{BASE}/offers/{offer['id']}/accept", acceptance).json()[
            "id"
        ]
        == first.json()["id"]
    )
    with b["chat"][0]() as db:
        assert db.get(Agreement, UUID(first.json()["id"])).buyer_id == b["chat"][2]
        assert (
            db.scalar(
                select(func.count())
                .select_from(StockReservation)
                .where(StockReservation.agreement_id == UUID(first.json()["id"]))
            )
            == 1
        )


def test_concurrent_account_claim_has_one_owner_and_rollback_restores_guest(browser):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import select

    b = browser
    pid, _cid, _neg = opened(b)
    token = b["main"].cookies[GUEST_COOKIE]
    with b["chat"][0]() as db:
        guests.claim(db, token, b["chat"][2])
        db.rollback()
    with b["chat"][0]() as db:
        assert db.get(ConversationParticipant, pid).user_id is None
        assert db.get(AnonymousSession, pid).linked_user_id is None

    def claim(user_id):
        try:
            with b["chat"][0].begin() as db:
                db.scalar(select(User).where(User.id == user_id).with_for_update())
                guests.claim(db, token, user_id)
            return user_id
        except sessions.InvalidSession:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(claim, [b["chat"][1], b["chat"][2]]))
    winners = [r for r in result if r]
    assert len(winners) == 1
    with b["chat"][0]() as db:
        assert db.get(ConversationParticipant, pid).user_id == winners[0]
        assert db.get(ConversationClaim, pid).user_id == winners[0]


def test_claimed_guest_model_usage_cannot_bypass_account_limit(browser):
    import asyncio

    from api.modules.dialogue.budget import Limits
    from api.modules.dialogue.orchestration import interpret_turn
    from verification.test_dialogue_service import Synthetic

    b = browser
    pid, cid, neg = opened(b)
    first = say(b, cid, neg, "Can I pay 850 total?")
    model = Synthetic()
    limits = Limits(buyer_per_minute=1)
    result = asyncio.run(
        interpret_turn(
            b["chat"][0],
            buyer_id=pid,
            negotiation_id=UUID(neg["id"]),
            message_id=UUID(first["id"]),
            model=model,
            limits=limits,
        )
    )
    assert result["status"] == "interpreted"
    login(b)
    second = say(b, cid, neg, "Can I pay 850 total?")
    result = asyncio.run(
        interpret_turn(
            b["chat"][0],
            buyer_id=b["chat"][2],
            negotiation_id=UUID(neg["id"]),
            message_id=UUID(second["id"]),
            model=model,
            limits=limits,
        )
    )
    assert result["status"] == "unavailable" and model.calls == 1


def test_guest_write_budget_and_redis_outage_never_append(browser, monkeypatch):
    from redis.exceptions import RedisError

    from api.modules.conversations import guest_http as transport
    from api.v1.utils.config import settings

    b = browser
    _pid, cid, _neg = opened(b)
    monkeypatch.setattr(settings, "GUEST_CONVERSATION_WRITE_PER_MINUTE", 2)
    result = b["post"](
        b["main"],
        f"{BASE}/{cid}/messages",
        {"client_id": str(uuid4()), "text": "not admitted"},
    )
    assert result.status_code == 429 and int(result.headers["Retry-After"]) > 0

    class Failed:
        async def __aenter__(self):
            raise RedisError("synthetic unavailable")

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(transport, "create_redis_client", lambda _: Failed())
    result = b["post"](
        b["main"],
        f"{BASE}/{cid}/messages",
        {"client_id": str(uuid4()), "text": "still not admitted"},
    )
    assert result.status_code == 503
    with b["chat"][0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ConversationMessage)
                .where(ConversationMessage.conversation_id == UUID(cid))
            )
            == 0
        )
