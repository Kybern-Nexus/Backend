"""Real ledger context is scoped, bounded, attributable and never purchase proof."""

# ruff: noqa: F811
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import delete
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_pricepal_service import request
from api.modules.pricepal.service import decide
from api.modules.pricepal.context import store_history
from api.modules.pricepal.models import DecisionRecord
from api.modules.conversations import service as conversations, schemas
from api.modules.conversations.models import Conversation, NegotiationSession
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


def another(db, buyer, cid, old):
    return conversations.start(
        db,
        buyer,
        cid,
        schemas.Start(
            product_id=old.product_id,
            variant_id=old.variant_id,
            unit_id=old.unit_id,
            quantity=str(old.quantity),
        ),
    )


def test_history_records_provenance_without_turning_prices_into_purchases(chat):
    factory, _, buyer, store, cid, nid = chat
    with factory.begin() as db:
        old = db.get(NegotiationSession, nid)
        prior = decide(
            db, db.get(User, buyer), nid, request(db, nid, bid_total_minor=100000)
        )
        next_neg = another(db, db.get(User, buyer), cid, old)
        output = decide(db, db.get(User, buyer), next_neg.id, request(db, next_neg.id))
        record = db.get(DecisionRecord, output["decision_id"])
        history = record.audit["store_history"]
        assert history["store_id"] == str(store) and history["buyer_id"] == str(buyer)
        assert history["samples"][0]["decision_id"] == prior["decision_id"]
        assert history["samples"][0]["action"] == "price_authorized"
        assert (
            history["completed_purchases"] is None
            and not history["purchase_history_available"]
        )
        assert "store_history" not in output
        assert "minimum" not in history["samples"][0]


def test_empty_and_old_history_remain_unknown_not_zero_purchases(chat):
    factory, _, buyer, store, cid, nid = chat
    with factory.begin() as db:
        neg = db.get(NegotiationSession, nid)
        assert store_history(db, neg, SimpleNamespace(id=store))["samples"] == []
        decide(db, db.get(User, buyer), nid, request(db, nid))
        next_neg = another(db, db.get(User, buyer), cid, neg)
        history = store_history(
            db, next_neg, SimpleNamespace(id=store), now=utcnow() + timedelta(days=91)
        )
        assert history["samples"] == [] and history["completed_purchases"] is None


def test_other_buyers_and_store_scopes_cannot_enter_context(chat):
    factory, _, buyer, store, cid, nid = chat
    outsider = uuid4()
    other_cid = None
    try:
        with factory.begin() as db:
            db.add(
                User(
                    id=outsider,
                    email=f"{outsider}@example.test",
                    first_name="Synthetic",
                    last_name="Other",
                    role=RoleType.BUYER,
                    email_verified=True,
                )
            )
            db.flush()
            conv = conversations.new_relationship(db, db.get(User, outsider), store)
            other_cid = conv.id
            neg = another(
                db, db.get(User, outsider), conv.id, db.get(NegotiationSession, nid)
            )
            decide(
                db,
                db.get(User, outsider),
                neg.id,
                request(db, neg.id, bid_total_minor=100000),
            )
        with factory.begin() as db:
            neg = db.get(NegotiationSession, nid)
            assert store_history(db, neg, SimpleNamespace(id=store))["samples"] == []
            with pytest.raises(HTTPException):
                store_history(db, neg, SimpleNamespace(id=uuid4()))
    finally:
        with factory.begin() as db:
            if other_cid:
                db.execute(delete(Conversation).where(Conversation.id == other_cid))
            db.execute(delete(User).where(User.id == outsider))


def test_history_sampling_is_bounded_and_reports_truncation(chat):
    factory, _, buyer, store, cid, nid = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        for _ in range(51):
            decide(db, user, nid, request(db, nid, bid_total_minor=50000))
        neg = another(db, user, cid, db.get(NegotiationSession, nid))
        history = store_history(db, neg, SimpleNamespace(id=store))
        assert len(history["samples"]) == 50 and history["truncated"]


def comparable_source(db, nid):
    from api.modules.catalog.models import CatalogProduct, CatalogVariant

    neg = db.get(NegotiationSession, nid)
    p = db.get(CatalogProduct, neg.product_id)
    v = db.get(CatalogVariant, neg.variant_id)
    p.name = f"Synthetic comparable {uuid4()}"
    db.flush()
    # Model a selection in another store with identical public attributes.
    source = SimpleNamespace(
        **{
            key: getattr(p, key)
            for key in (
                "name",
                "category",
                "attributes",
                "currency",
                "quantity_kind",
                "base_unit",
                "price_basis_quantity",
            )
        },
        store_id=uuid4(),
    )
    return source, p, v


def test_comparables_are_public_observations_not_equivalence_or_private_prices(chat):
    from api.modules.pricepal.context import public_comparables

    factory, _, _, _, _, nid = chat
    with factory.begin() as db:
        source, product, variant = comparable_source(db, nid)
        context = public_comparables(db, source, variant)
        assert len(context["samples"]) == 1
        sample = context["samples"][0]
        assert sample["product_id"] == str(product.id)
        assert sample["asking_price_minor"] == (
            variant.asking_price_minor or product.asking_price_minor
        )
        assert set(sample) == {
            "product_id",
            "variant_id",
            "store_id",
            "product_version",
            "variant_version",
            "asking_price_minor",
        }
        assert not context["pricing_eligible"]
        assert "condition" in context["missing_verification"]
        assert public_comparables(db, product, variant)["samples"] == []
        source.base_unit = "unverified-other-unit"
        assert public_comparables(db, source, variant)["samples"] == []


@pytest.mark.parametrize(
    "unavailable",
    ["draft", "inactive_variant", "empty_stock", "closed_store", "deleted_store"],
)
def test_comparables_recheck_live_visibility_and_availability(chat, unavailable):
    from api.modules.pricepal.context import public_comparables
    from api.v1.app.store.models.store_model import Store

    factory, _, _, store, _, nid = chat
    with factory.begin() as db:
        source, product, variant = comparable_source(db, nid)
        if unavailable == "draft":
            product.state = "draft"
        elif unavailable == "inactive_variant":
            variant.active = False
        elif unavailable == "empty_stock":
            variant.on_hand_base = variant.reserved_base
        elif unavailable == "closed_store":
            db.get(Store, store).accepting_orders = False
        else:
            db.get(Store, store).deleted_at = utcnow()
        db.flush()
        assert public_comparables(db, source, variant)["samples"] == []


def test_comparable_samples_are_bounded_and_use_variant_public_overrides(chat):
    from api.modules.pricepal.context import public_comparables
    from api.modules.catalog.models import CatalogVariant

    factory, _, _, _, _, nid = chat
    with factory.begin() as db:
        source, product, variant = comparable_source(db, nid)
        for index in range(21):
            db.add(
                CatalogVariant(
                    product_id=product.id,
                    sku=f"context-{index}",
                    attributes=variant.attributes,
                    asking_price_minor=91000,
                    private_minimum_minor=77777,
                    on_hand_base=10,
                )
            )
        db.flush()
        context = public_comparables(db, source, variant)
        assert len(context["samples"]) == 20 and context["truncated"]
        assert any(row["asking_price_minor"] == 91000 for row in context["samples"])
        assert "77777" not in str(context)
