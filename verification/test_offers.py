"""Scoped immutable offers, signed summaries, stale authority and duplicate agreement safety."""

# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, func
from sqlalchemy.exc import DBAPIError
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_pricepal_service import request
from api.modules.pricepal.service import decide
from api.modules.offers import service as offers, schemas
from api.modules.offers.models import Offer, Agreement
from api.modules.conversations import service as conversations, schemas as cs
from api.modules.conversations.models import NegotiationSession
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.v1.app.user.models.user_model import User
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


def price_offer(db, buyer, nid):
    user = db.get(User, buyer)
    decision = decide(db, user, nid, request(db, nid))
    body = schemas.Issue(
        client_id=uuid4(),
        expected_epoch=decision["epoch"],
        decision_id=decision["decision_id"],
    )
    return offers.issue(db, user, nid, body), body


def confirmation(summary):
    return schemas.Accept(
        summary_token=summary["summary_token"],
        confirmed=True,
        delivery_terms_acknowledged=True,
    )


def test_offer_summary_acceptance_is_explicit_immutable_and_does_not_hold_stock(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        offer, body = price_offer(db, buyer, nid)
        assert offer["expires_at"] - offer["created_at"] == timedelta(hours=24)
        user = db.get(User, buyer)
        assert offers.issue(db, user, nid, body)["id"] == offer["id"]
        summary = offers.summary(db, user, offer["id"])
        assert not summary["agreement_created"] and not summary["stock_secured"]
        assert summary["offer"]["terms"]["delivery_status"] == "unresolved"
        assert db.scalar(select(func.count()).select_from(Agreement)) == 0
        result = offers.accept(db, user, offer["id"], confirmation(summary))
        assert result["status"] == "accepted" and not result["stock_secured"]
        assert result["expires_at"] == offer["expires_at"]
        assert offers.accept(db, user, offer["id"], confirmation(summary)) == result
        neg = db.get(NegotiationSession, nid)
        assert neg.state == "closed"
        assert db.get(CatalogVariant, neg.variant_id).reserved_base == 0
        oid, aid = UUID(offer["id"]), UUID(result["id"])
    for model, ident in [(Offer, oid), (Agreement, aid)]:
        with pytest.raises(DBAPIError):
            with factory.begin() as db:
                db.get(model, ident).total_minor = 1


def test_price_change_before_acceptance_rejects_but_after_agreement_preserves_terms(
    chat,
):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        user = db.get(User, buyer)
        summary = offers.summary(db, user, offer["id"])
        product = db.get(CatalogProduct, db.get(NegotiationSession, nid).product_id)
        product.asking_price_minor += 10000
        product.version += 1
        db.flush()
        with pytest.raises(HTTPException):
            offers.accept(db, user, offer["id"], confirmation(summary))
        fresh, _ = price_offer(db, buyer, nid)
        deal = offers.accept(
            db, user, fresh["id"], confirmation(offers.summary(db, user, fresh["id"]))
        )
        product.asking_price_minor += 10000
        product.version += 1
        db.flush()
        listed = offers.listing(db, user, nid)
        assert listed["agreement"]["total_minor"] == deal["total_minor"]
        assert listed["agreement"]["expires_at"] == deal["expires_at"]


def test_takeover_invalidates_prepared_summary_but_new_summary_can_use_valid_offer(
    chat,
):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        user = db.get(User, buyer)
        old = offers.summary(db, user, offer["id"])
        conversations.control(
            db,
            db.get(User, seller),
            nid,
            cs.Control(
                expected_epoch=db.get(NegotiationSession, nid).epoch, action="takeover"
            ),
        )
        with pytest.raises(HTTPException):
            offers.accept(db, user, offer["id"], confirmation(old))
        fresh = offers.summary(db, user, offer["id"])
        assert (
            offers.accept(db, user, offer["id"], confirmation(fresh))["status"]
            == "accepted"
        )


def test_offer_expiry_is_per_version_and_does_not_close_relationship(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        first, _ = price_offer(db, buyer, nid)
        user = db.get(User, buyer)
        decision = decide(db, user, nid, request(db, nid))
        second = offers.issue(
            db,
            user,
            nid,
            schemas.Issue(
                client_id=uuid4(),
                expected_epoch=decision["epoch"],
                decision_id=decision["decision_id"],
            ),
            now=first["created_at"] + timedelta(hours=1),
        )
        listed = offers.listing(db, user, nid, now=first["expires_at"])
        assert {r["id"]: r["status"] for r in listed["items"]} == {
            first["id"]: "expired",
            second["id"]: "active",
        }
        assert db.get(NegotiationSession, nid).state == "open"
        with pytest.raises(HTTPException):
            offers.summary(db, user, first["id"], now=first["expires_at"])


def test_explicit_seller_exception_is_scoped_revocable_and_never_changes_floor(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        review = conversations.request_review(
            db, user, nid, cs.ReviewRequest(expected_epoch=1, consent_to_wait=True)
        )
        conversations.decide_review(
            db,
            db.get(User, seller),
            review.id,
            cs.ReviewDecision(
                expected_epoch=2,
                decision="approve",
                confirmed=True,
                total_minor=70000,
                conditions="Selected quantity only",
            ),
        )
        body = schemas.Issue(
            client_id=uuid4(),
            expected_epoch=3,
            review_id=review.id,
            conditions_confirmed=True,
        )
        with pytest.raises(HTTPException):
            offers.issue(db, user, nid, body)
        offer = offers.issue(db, db.get(User, seller), nid, body)
        assert offer["total_minor"] == 70000
        assert offer["expires_at"] - offer["created_at"] == timedelta(hours=24)
        summary = offers.summary(db, user, offer["id"])
        conversations.withdraw_review(
            db, db.get(User, seller), review.id, db.get(NegotiationSession, nid).epoch
        )
        with pytest.raises(HTTPException):
            offers.accept(db, user, offer["id"], confirmation(summary))
        assert (
            db.get(
                CatalogProduct, db.get(NegotiationSession, nid).product_id
            ).private_minimum_minor
            == 80000
        )


def test_concurrent_acceptance_creates_one_agreement(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        body = confirmation(offers.summary(db, db.get(User, buyer), offer["id"]))

    def run(_):
        with factory.begin() as db:
            return offers.accept(db, db.get(User, buyer), offer["id"], body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert results[0] == results[1]
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Agreement)
                .where(Agreement.negotiation_id == nid)
            )
            == 1
        )


def test_other_buyer_cannot_read_or_accept_offer_and_tampered_summary_fails(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        with pytest.raises(HTTPException):
            offers.summary(db, SimpleNamespace(id=uuid4()), offer["id"])
        with pytest.raises(HTTPException):
            offers.accept(
                db,
                db.get(User, buyer),
                offer["id"],
                schemas.Accept(
                    summary_token="tampered",
                    confirmed=True,
                    delivery_terms_acknowledged=True,
                ),
            )


def test_stock_rechecked_and_optional_reservation_never_silently_skipped(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        offer, _ = price_offer(db, buyer, nid)
        summary = offers.summary(db, user, offer["id"])
        variant = db.get(CatalogVariant, db.get(NegotiationSession, nid).variant_id)
        variant.on_hand_base = 0
        db.flush()
        with pytest.raises(HTTPException):
            offers.accept(db, user, offer["id"], confirmation(summary))
        variant.on_hand_base = 10
        db.flush()
        conversations.write_policy(
            db,
            db.get(User, seller),
            cs.PolicyWrite(
                expected_version=0, rules=cs.Rules(stock_policy="agreement_reservation")
            ),
        )
        fresh, _ = price_offer(db, buyer, nid)
        prepared = offers.summary(db, user, fresh["id"])
        assert not prepared["stock_secured"] and variant.reserved_base == 0
        accepted = offers.accept(db, user, fresh["id"], confirmation(prepared))
        assert accepted["stock_secured"] and variant.reserved_base == 1


def test_strict_confirmation_and_no_agreement_from_chat_text():
    for bad in (1, "true", False, None):
        with pytest.raises(ValidationError):
            schemas.Accept(
                summary_token="x", confirmed=bad, delivery_terms_acknowledged=True
            )
        with pytest.raises(ValidationError):
            schemas.Issue(
                client_id=uuid4(),
                expected_epoch=1,
                review_id=uuid4(),
                conditions_confirmed=bad,
            )


def test_buyer_can_accept_last_offer_while_waiting_and_pending_review_is_withdrawn(
    chat,
):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        offer, _ = price_offer(db, buyer, nid)
        review = conversations.request_review(
            db,
            user,
            nid,
            cs.ReviewRequest(
                expected_epoch=db.get(NegotiationSession, nid).epoch,
                consent_to_wait=True,
            ),
        )
        result = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
        assert result["status"] == "accepted" and review.state == "withdrawn"


def test_ambiguous_and_accepting_chat_words_cannot_create_agreement(chat):
    factory, _, buyer, _, cid, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        price_offer(db, buyer, nid)
        for text in ("okay", "deal", "I'll take it"):
            conversations.post_message(
                db,
                user,
                cid,
                cs.MessageCreate(client_id=uuid4(), negotiation_id=nid, text=text),
            )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Agreement)
                .where(Agreement.negotiation_id == nid)
            )
            == 0
        )


def test_summary_expiry_and_changed_unit_terms_require_fresh_summary(chat):
    from api.modules.catalog.models import CatalogUnit

    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        offer, _ = price_offer(db, buyer, nid)
        summary = offers.summary(db, user, offer["id"])
        with pytest.raises(HTTPException):
            offers.accept(
                db,
                user,
                offer["id"],
                confirmation(summary),
                now=utcnow() + timedelta(minutes=6),
            )
        unit = db.get(CatalogUnit, db.get(NegotiationSession, nid).unit_id)
        unit.name = "Updated kg"
        db.flush()
        with pytest.raises(HTTPException):
            offers.accept(db, user, offer["id"], confirmation(summary))


def test_reconfirmed_seller_offer_has_own_day_of_validity(chat):
    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        review = conversations.request_review(
            db, user, nid, cs.ReviewRequest(expected_epoch=1, consent_to_wait=True)
        )
        conversations.decide_review(
            db,
            db.get(User, seller),
            review.id,
            cs.ReviewDecision(
                expected_epoch=2, decision="approve", confirmed=True, total_minor=70000
            ),
        )
        issued_at = review.expires_at - timedelta(hours=1)
        offer = offers.issue(
            db,
            db.get(User, seller),
            nid,
            schemas.Issue(
                client_id=uuid4(),
                expected_epoch=3,
                review_id=review.id,
                conditions_confirmed=True,
            ),
            now=issued_at,
        )
        assert offer["expires_at"] - issued_at == timedelta(hours=24)
        later = review.expires_at + timedelta(minutes=1)
        summary = offers.summary(db, user, offer["id"], now=later)
        assert (
            offers.accept(db, user, offer["id"], confirmation(summary), now=later)[
                "total_minor"
            ]
            == 70000
        )


def test_offer_history_is_paginated_and_all_versions_remain_accessible(chat):
    factory, _, buyer, _, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        ids = {price_offer(db, buyer, nid)[0]["id"] for _ in range(21)}
        first = offers.listing(db, user, nid, page=1)
        second = offers.listing(db, user, nid, page=2)
        assert len(first["items"]) == 20 and first["has_more"]
        assert len(second["items"]) == 1 and not second["has_more"]
        assert {r["id"] for r in first["items"] + second["items"]} == ids


def test_agreement_history_remains_readable_after_store_closes(chat):
    from api.v1.app.store.models.store_model import Store

    factory, _, buyer, store_id, _, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        offer, _ = price_offer(db, buyer, nid)
        accepted = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
        db.get(Store, store_id).deleted_at = utcnow()
        db.flush()
        assert offers.listing(db, user, nid)["agreement"]["id"] == accepted["id"]
        with pytest.raises(HTTPException):
            offers.summary(db, user, offer["id"])


def test_direct_seller_offer_does_not_invent_waiting_consent_or_change_minimum(chat):
    from api.modules.conversations.models import SellerReview

    factory, seller, buyer, _, _, nid = chat
    with factory.begin() as db:
        body = schemas.Issue(
            client_id=uuid4(),
            expected_epoch=1,
            seller_total_minor=70000,
            conditions="This selection only",
            conditions_confirmed=True,
        )
        with pytest.raises(HTTPException):
            offers.issue(db, db.get(User, buyer), nid, body)
        offer = offers.issue(db, db.get(User, seller), nid, body)
        assert (
            db.scalar(
                select(func.count())
                .select_from(SellerReview)
                .where(SellerReview.negotiation_id == nid)
            )
            == 0
        )
        user = db.get(User, buyer)
        accepted = offers.accept(
            db, user, offer["id"], confirmation(offers.summary(db, user, offer["id"]))
        )
        assert accepted["total_minor"] == 70000
        assert (
            db.get(
                CatalogProduct, db.get(NegotiationSession, nid).product_id
            ).private_minimum_minor
            == 80000
        )


@pytest.mark.parametrize("completion", ["accepted", "closed"])
@pytest.mark.parametrize("speaker", ["buyer", "seller"])
def test_completed_deal_keeps_store_conversation_open_without_new_authority(
    chat, monkeypatch, completion, speaker
):
    """Post-sale chat is store context, never a new instruction for an old deal."""
    from api.modules.dialogue import queue
    from api.modules.dialogue.models import Turn
    from api.modules.pricepal.models import DecisionRecord

    factory, seller, buyer, _, cid, nid = chat
    # Exercise the no-context boundary even when model conversation is enabled;
    # no provider call or model invocation is needed for store-level messages.
    monkeypatch.setattr(queue, "enabled", lambda: True)
    with factory.begin() as db:
        buyer_user = db.get(User, buyer)
        if completion == "accepted":
            issued, _ = price_offer(db, buyer, nid)
            summary = offers.summary(db, buyer_user, issued["id"])
            offers.accept(db, buyer_user, issued["id"], confirmation(summary))
        else:
            conversations.control(
                db, buyer_user, nid, cs.Control(action="close", expected_epoch=1)
            )
        neg = db.get(NegotiationSession, nid)
        assert neg.state == "closed"
        authority = (neg.epoch, neg.control_token, neg.controller)
        snapshots = {}
        for model in (Offer, Agreement, DecisionRecord):
            snapshots[model] = list(
                db.scalars(select(model.id).where(model.negotiation_id == nid))
            )
        user = db.get(User, buyer if speaker == "buyer" else seller)
        invalid = cs.MessageCreate(
            client_id=uuid4(), text="Please update me about this purchase",
            negotiation_id=nid, expected_epoch=neg.epoch,
        )
        with pytest.raises(HTTPException) as closed:
            conversations.post_message(db, user, cid, invalid)
        assert closed.value.status_code == 409
        body = cs.MessageCreate(
            client_id=uuid4(), text="Please update me about this purchase"
        )
        row = conversations.post_message(db, user, cid, body)
        assert row.negotiation_id is None
        assert row.author_kind == speaker
        assert body.text not in row.ciphertext
        conv, _ = conversations.access(db, user, cid)
        assert conversations.message_dict(conv, row)["text"] == body.text
        assert conversations.post_message(db, user, cid, body).id == row.id
        assert db.get(Turn, row.id) is None
        assert neg.state == "closed"
        assert (neg.epoch, neg.control_token, neg.controller) == authority
        for model, before in snapshots.items():
            assert list(
                db.scalars(select(model.id).where(model.negotiation_id == nid))
            ) == before
