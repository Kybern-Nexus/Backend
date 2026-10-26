"""Real catalog facts require privileged reviewed equivalence, never text/claims."""

# ruff: noqa: F811
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4, UUID
import pytest
from sqlalchemy import select, event
from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_pricepal_service import request
from api.modules.catalog import service as catalog_service, schemas
from api.modules.catalog.models import CatalogUnit
from api.modules.conversations.models import NegotiationSession
from api.modules.commerce.models import FulfilmentSettings
from api.modules.commerce.fulfilment_schemas import Terms, Pickup
from api.modules.pricepal.catalog_comparisons import LOCAL_COMPARISON, record_review
from api.modules.pricepal.comparisons import ComparisonScope, load_comparison
from api.modules.pricepal.service import decide
from api.modules.pricepal.models import DecisionRecord
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


@pytest.fixture
def reviewed_pair(chat):
    factory, _, buyer_id, store_id, _, negotiation_id = chat
    # The additional merchant/catalog rows are transaction-local and rolled back;
    # no extra synthetic stores, outbox jobs or equivalence reviews survive.
    with factory() as db:
        transaction = db.begin()
        try:
            now = utcnow()
            neg = db.get(NegotiationSession, negotiation_id)
            scope = ComparisonScope(
                store_id, neg.product_id, neg.variant_id, Decimal("1")
            )
            other_user = User(
                id=uuid4(),
                email=f"comparison-{uuid4()}@example.test",
                role=RoleType.MERCHANT,
                first_name="Synthetic",
                last_name="Merchant",
                email_verified=True,
            )
            db.add(other_user)
            db.flush()
            other_store = Store(
                id=uuid4(),
                owner_id=other_user.id,
                store_name=f"Comparison {uuid4()}",
                location="Synthetic Lagos",
                address="Synthetic physical shop",
            )
            db.add(other_store)
            db.flush()
            other = catalog_service.create_product(
                db,
                other_user,
                schemas.ProductCreate(
                    name="Synthetic rice",
                    category="Raw food",
                    base_unit="kg",
                    quantity_kind="measure",
                    asking_price_minor=90000,
                    negotiable=True,
                    private_minimum_minor=70000,
                ),
            )
            variant = catalog_service.add_variant(
                db,
                other_user,
                other.id,
                schemas.VariantCreate(
                    sku="white",
                    attributes={"grade": "premium"},
                    units=[
                        schemas.UnitCreate(
                            name="kg",
                            base_units_per_unit="1",
                            minimum_quantity="0.5",
                            increment="0.5",
                        )
                    ],
                ),
            )
            unit = db.scalar(
                select(CatalogUnit).where(CatalogUnit.variant_id == variant.id)
            )
            catalog_service.move_stock(
                db,
                other_user,
                variant.id,
                schemas.MovementCreate(
                    command_id=uuid4(),
                    unit_id=unit.id,
                    kind="restock",
                    quantity="10",
                    reason="Synthetic comparison stock",
                ),
            )
            other.state = "published"
            catalog_service.validate_publication(db, other)
            terms = Terms(
                pickup=Pickup(
                    enabled=True,
                    physical_location_confirmed=True,
                    address="Synthetic physical shop",
                    fee_minor=0,
                    ready_within_days=1,
                )
            ).model_dump(mode="json")
            for ident in (store_id, other_store.id):
                db.add(FulfilmentSettings(store_id=ident, revision=1, config=terms))
            db.flush()
            yield (
                db,
                scope,
                neg.unit_id,
                (other, variant, unit, other_store),
                now,
                buyer_id,
                negotiation_id,
            )
        finally:
            transaction.rollback()


def attest(db, variant, unit, now, **changes):
    return record_review(
        db,
        **{
            "variant_id": variant,
            "unit_id": unit,
            "canonical_key": "reviewed-authority:rice-grade-premium",
            "condition_key": "new-sealed",
            "delivery_basis_key": "reviewed-lagos-pickup-goods-only",
            "operator_ref": "synthetic-platform-reviewer",
            "evidence_ref": f"internal-review:{uuid4()}",
            "reviewed_at": now - timedelta(seconds=1),
            "expires_at": now + timedelta(days=1),
            **changes,
        },
    )


def approve_pair(data):
    db, scope, target_unit, (product, variant, unit, store), now, _, _ = data
    target = attest(db, scope.variant_id, target_unit, now)
    source = attest(db, variant.id, unit.id, now)
    return target, source


def test_matching_text_without_review_is_unknown_and_reviewed_live_quote_is_eligible(
    reviewed_pair,
):
    db, scope, _, (product, variant, unit, store), now, _, _ = reviewed_pair
    assert LOCAL_COMPARISON.read(db, scope, as_of=now) is None
    approve_pair(reviewed_pair)
    result = load_comparison(db, scope, now=now, source=LOCAL_COMPARISON)
    assert result["pricing_eligible"] and result["comparable_total_minor"] == 90000
    assert result["source_store_id"] == str(store.id)
    assert result["source_variant_id"] == str(variant.id)
    # The current public quote, not a review-time cached price, is observed.
    variant.asking_price_minor = 95000
    db.flush()
    assert LOCAL_COMPARISON.read(db, scope, as_of=now).total_minor == 95000


@pytest.mark.parametrize(
    "change",
    [
        "expired",
        "revoked",
        "future",
        "identity",
        "condition",
        "delivery",
        "facts",
        "description",
        "image",
        "terms",
        "stock",
        "paused",
        "draft",
        "suspended",
        "inactive_unit",
        "fractional_measure",
        "base_unit",
    ],
)
def test_ineligible_review_or_current_listing_fails_closed(reviewed_pair, change):
    db, scope, _, (product, variant, unit, store), now, _, _ = reviewed_pair
    _, review = approve_pair(reviewed_pair)
    if change == "expired":
        review.expires_at = now
    elif change == "revoked":
        review.revoked_at = now
    elif change == "future":
        review.reviewed_at = now + timedelta(seconds=1)
    elif change == "identity":
        review.canonical_key = "different-identity"
    elif change == "condition":
        review.condition_key = "used"
    elif change == "delivery":
        review.delivery_basis_key = "different-delivery-basis"
    elif change == "facts":
        variant.attributes = {"grade": "other"}
    elif change == "description":
        product.description = "Changed condition or product facts"
    elif change == "image":
        product.image_url = "https://untrusted.invalid/changed-cover"
    elif change == "terms":
        db.get(FulfilmentSettings, store.id).revision += 1
    elif change == "stock":
        variant.reserved_base = variant.on_hand_base
    elif change == "paused":
        store.accepting_orders = False
    elif change == "draft":
        product.state = "draft"
    elif change == "suspended":
        store.store_status = StoreStatus.SUSPENDED
    elif change == "inactive_unit":
        unit.active = False
    elif change == "fractional_measure":
        # Reviewed different measure cannot express the selected exact base quantity.
        unit.name = "Scoop"
        unit.description = "Exactly three kg per scoop"
        unit.base_units_per_unit = Decimal("3")
        attest(db, variant.id, unit.id, now, reviewed_at=now)
    elif change == "base_unit":
        product.base_unit = "g"
        unit.name = "g"
        attest(db, variant.id, unit.id, now, reviewed_at=now)
    db.flush()
    assert LOCAL_COMPARISON.read(db, scope, as_of=now) is None


def test_superseded_revoked_mapping_never_resurrects_old_matching_review(reviewed_pair):
    db, scope, _, (_, variant, unit, _), now, _, _ = reviewed_pair
    approve_pair(reviewed_pair)
    latest = attest(
        db,
        variant.id,
        unit.id,
        now,
        canonical_key="corrected-other-identity",
        reviewed_at=now,
    )
    latest.revoked_at = now
    db.flush()
    assert LOCAL_COMPARISON.read(db, scope, as_of=now) is None


def test_wrong_scope_and_unreviewed_selected_quantity_do_not_produce_evidence(
    reviewed_pair,
):
    db, scope, _, _, now, _, _ = reviewed_pair
    approve_pair(reviewed_pair)
    for wrong in (
        replace(scope, store_id=uuid4()),
        replace(scope, product_id=uuid4()),
        replace(scope, variant_id=uuid4()),
        replace(scope, base_quantity=Decimal("0.25")),
    ):
        assert LOCAL_COMPARISON.read(db, wrong, as_of=now) is None


def test_missing_actual_fulfilment_cannot_be_attested(reviewed_pair):
    db, scope, target_unit, _, now, _, _ = reviewed_pair
    terms = db.get(FulfilmentSettings, scope.store_id)
    terms.config = Terms().model_dump(mode="json")
    with pytest.raises(ValueError):
        attest(db, scope.variant_id, target_unit, now)


def test_default_engine_consumes_only_reviewed_source_and_keeps_provenance_private(
    reviewed_pair,
):
    db, scope, _, _, now, buyer_id, negotiation_id = reviewed_pair
    user = db.get(User, buyer_id)
    unknown = decide(db, user, negotiation_id, request(db, negotiation_id))
    approve_pair(reviewed_pair)
    known = decide(db, user, negotiation_id, request(db, negotiation_id))
    assert known["decision"]["total_minor"] < unknown["decision"]["total_minor"]
    assert known["decision"]["total_minor"] >= 80000
    assert "market_context" in known["decision"]["reasons"]
    assert "verified_comparison" not in known
    assert "source_store_id" not in str(known)
    row = db.get(DecisionRecord, UUID(known["decision_id"]))
    assert row.audit["verified_comparison"]["pricing_eligible"]
    assert row.audit["verified_comparison"]["revision"].startswith("catalog-reviewed:")


def test_local_source_never_reads_private_conversation_or_negotiation_history(
    reviewed_pair,
):
    db, scope, _, _, now, _, _ = reviewed_pair
    approve_pair(reviewed_pair)
    statements = []

    def observed(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", observed)
    try:
        assert LOCAL_COMPARISON.read(db, scope, as_of=now) is not None
    finally:
        event.remove(engine, "before_cursor_execute", observed)
    assert statements
    assert not any(
        table in sql
        for sql in statements
        for table in (
            "store_conversation_messages",
            "store_negotiation_sessions",
            "pricepal_decisions",
            "pricepal_offers",
            "pricepal_agreements",
            "dialogue_invocations",
        )
    )
