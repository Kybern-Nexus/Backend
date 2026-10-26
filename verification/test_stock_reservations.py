"""Internal hold invariants on real PostgreSQL; public policies stay gated."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, delete, update, func
from sqlalchemy.exc import DBAPIError
from verification.test_conversations import chat, catalog, identity, work
from verification.test_offers import price_offer, confirmation
from api.modules.conversations import service as conversations, schemas as cs
from api.modules.conversations.models import NegotiationSession
from api.modules.offers import service as offers
from api.modules.offers.models import Agreement, Offer
from api.modules.catalog.models import CatalogVariant, CatalogProduct
from api.modules.catalog import service as stock, schemas as ss
from api.modules.commerce import reservations as r
from api.modules.commerce.reservation_models import (
    StockReservation,
    StockReservationEvent,
)
from api.v1.app.user.models.user_model import User
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


@pytest.fixture
def scope(request):
    ctx = request.getfixturevalue("chat")
    yield ctx
    with ctx[0].begin() as db:
        ids = list(
            db.scalars(
                select(StockReservation.id)
                .join(Agreement)
                .where(Agreement.buyer_id == ctx[2])
            )
        )
        for ident in ids:
            r.release(db, ident)
        db.execute(delete(StockReservation).where(StockReservation.id.in_(ids)))


def agreement(ctx, *, policy="agreement_reservation", next_session=False):
    with ctx[0].begin() as db:
        # Set policy through the real merchant path before issuing the offer.
        from api.modules.conversations.models import PolicyVersion

        current = db.scalar(
            select(PolicyVersion)
            .where(PolicyVersion.store_id == ctx[3], PolicyVersion.product_id.is_(None))
            .order_by(PolicyVersion.version.desc())
        )
        conversations.write_policy(
            db,
            db.get(User, ctx[1]),
            cs.PolicyWrite(
                expected_version=current.version if current else 0,
                rules=cs.Rules(stock_policy=policy),
            ),
        )
        old = db.get(NegotiationSession, ctx[5])
        neg = (
            conversations.start(
                db,
                db.get(User, ctx[2]),
                ctx[4],
                cs.Start(
                    product_id=old.product_id,
                    variant_id=old.variant_id,
                    unit_id=old.unit_id,
                    quantity="1",
                ),
            )
            if next_session
            else old
        )
        offer, _ = price_offer(db, ctx[2], neg.id)
        issued = db.get(Offer, offer["id"])
        # No production bypass: acceptance for this optional policy is gated.
        # Seed the already-accepted domain record to exercise only the core.
        row = Agreement(
            offer_id=issued.id,
            negotiation_id=neg.id,
            buyer_id=ctx[2],
            total_minor=issued.total_minor,
            terms=issued.terms,
            created_at=issued.created_at,
            expires_at=issued.expires_at,
        )
        db.add(row)
        neg.state = "closed"
        conversations.bump(neg)
        db.flush()
        return row.id, neg.variant_id, row.created_at, row.expires_at


def reserve(ctx, ident, **kwargs):
    with ctx[0].begin() as db:
        return r.reserve_agreement(db, ident, **kwargs)


def test_exact_hold_replay_release_and_immutable_audit(scope):
    aid, vid, _, expiry = agreement(scope)
    value = reserve(scope, aid)
    assert value["stock_secured"] and not value["payment_ready"]
    assert value["expires_at"] < expiry and value["quantity_base"] == "1"
    assert reserve(scope, aid) == value
    with scope[0].begin() as db:
        variant = db.get(CatalogVariant, vid)
        assert variant.on_hand_base == 10 and variant.reserved_base == 1
        assert r.release(db, UUID(value["id"]))["state"] == "released"
        assert r.release(db, UUID(value["id"]))["state"] == "released"
        assert variant.on_hand_base == 10 and variant.reserved_base == 0
        events = list(
            db.scalars(
                select(StockReservationEvent).where(
                    StockReservationEvent.reservation_id == UUID(value["id"])
                )
            )
        )
        assert sorted(e.kind for e in events) == ["created", "released"]
    assert reserve(scope, aid)["state"] == "released"
    for model, changes in [
        (StockReservation, {"quantity_base": 2}),
        (StockReservation, {"state": "active"}),
        (StockReservationEvent, {"reserved_after": 99}),
    ]:
        with pytest.raises(DBAPIError):
            with scope[0].begin() as db:
                db.execute(update(model).values(**changes))
    with pytest.raises(DBAPIError):
        with scope[0].begin() as db:
            db.execute(delete(StockReservationEvent))


def test_payment_default_cannot_create_early_hold(scope):
    aid, vid, _, _ = agreement(scope, policy="payment")
    with pytest.raises(HTTPException):
        reserve(scope, aid)
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 0


def test_last_unit_parallel_holds_allow_only_one(scope):
    a, vid, _, _ = agreement(scope)
    b, _, _, _ = agreement(scope, next_session=True)
    with scope[0].begin() as db:
        db.get(CatalogVariant, vid).on_hand_base = 1

    def attempt(ident):
        try:
            return reserve(scope, ident)
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(attempt, [a, b]))
    assert sum(v is not None for v in values) == 1
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 1
        assert db.scalar(select(func.count()).select_from(StockReservationEvent)) == 1


def test_duplicate_parallel_hold_does_not_reserve_twice(scope):
    aid, vid, _, _ = agreement(scope)
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda _: reserve(scope, aid), range(2)))
    assert values[0]["id"] == values[1]["id"]
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 1


def test_expiry_is_restart_safe_idempotent_and_keeps_agreed_price_valid(scope):
    aid, vid, _, expiry = agreement(scope)
    value = reserve(scope, aid)
    future = value["expires_at"]
    with scope[0].begin() as db:
        assert r.expire_due(db, now=future - timedelta(microseconds=1))["expired"] == 0
    with scope[0].begin() as db:
        assert r.expire_due(db, now=future)["expired"] == 1
    with scope[0].begin() as db:
        assert r.expire_due(db, now=future)["expired"] == 0
        assert db.get(CatalogVariant, vid).reserved_base == 0
        assert db.get(Agreement, aid).expires_at == expiry and expiry > future
        assert r.reserve_agreement(db, aid, now=future)["state"] == "expired"


def test_parallel_expiry_and_cancel_never_release_twice(scope):
    aid, vid, _, _ = agreement(scope)
    value = reserve(scope, aid)
    rid = UUID(value["id"])

    def close(_):
        with scope[0].begin() as db:
            return r.release(db, rid, now=value["expires_at"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(close, range(2)))
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(StockReservationEvent)
                .where(StockReservationEvent.reservation_id == rid)
            )
            == 2
        )


def test_merchant_stock_adjustments_cannot_spend_held_capacity(scope):
    aid, vid, _, _ = agreement(scope)
    reserve(scope, aid)
    with scope[0]() as db:
        unit = db.get(NegotiationSession, scope[5]).unit_id
    with pytest.raises(HTTPException):
        with scope[0].begin() as db:
            stock.move_stock(
                db,
                db.get(User, scope[1]),
                vid,
                ss.MovementCreate(
                    command_id=uuid4(),
                    unit_id=unit,
                    kind="external_sale",
                    quantity="10",
                    reason="Synthetic outside sale",
                ),
            )
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).on_hand_base == 10


def test_transaction_failure_rolls_back_counter_and_hold(scope, monkeypatch):
    aid, vid, _, _ = agreement(scope)

    def fail(*args):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr(r, "event", fail)
    with pytest.raises(RuntimeError):
        reserve(scope, aid)
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 0
        assert db.scalar(select(func.count()).select_from(StockReservation)) == 0


def test_clock_and_batch_bounds(scope):
    with pytest.raises(ValueError):
        r.expire_due(None, limit=1001)
    with pytest.raises(ValueError):
        r.instant(utcnow().replace(tzinfo=None))


def test_expiry_sweep_skips_contended_product_then_recovers(scope):
    aid, vid, _, _ = agreement(scope)
    value = reserve(scope, aid)
    with scope[0].begin() as locked:
        product = locked.get(CatalogVariant, vid).product_id
        locked.scalar(
            select(CatalogProduct).where(CatalogProduct.id == product).with_for_update()
        )

        def sweep():
            with scope[0].begin() as db:
                return r.expire_due(db, now=value["expires_at"])

        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(sweep).result(timeout=5)["expired"] == 0
    with scope[0].begin() as db:
        assert r.expire_due(db, now=value["expires_at"])["expired"] == 1


def test_expiry_batch_limit_conserves_remaining_reservations(scope):
    aid, vid, _, _ = agreement(scope)
    a = reserve(scope, aid)
    bid, _, _, _ = agreement(scope, next_session=True)
    b = reserve(scope, bid)
    now = max(a["expires_at"], b["expires_at"])
    with scope[0].begin() as db:
        assert r.expire_due(db, now=now, limit=1)["expired"] == 1
        assert db.get(CatalogVariant, vid).reserved_base == 1
    with scope[0].begin() as db:
        assert r.expire_due(db, now=now, limit=1)["expired"] == 1
        assert db.get(CatalogVariant, vid).reserved_base == 0


@pytest.mark.parametrize("change", ["conversion", "variant"])
def test_changed_selection_cannot_acquire_a_hold(scope, change):
    from api.modules.catalog.models import CatalogUnit

    aid, vid, _, _ = agreement(scope)
    with scope[0].begin() as db:
        neg = db.get(NegotiationSession, scope[5])
        if change == "conversion":
            db.get(CatalogUnit, neg.unit_id).base_units_per_unit = 2
        else:
            db.get(CatalogVariant, vid).attributes = {"grade": "different"}
    with pytest.raises(HTTPException):
        reserve(scope, aid)
    with scope[0]() as db:
        assert db.get(CatalogVariant, vid).reserved_base == 0
