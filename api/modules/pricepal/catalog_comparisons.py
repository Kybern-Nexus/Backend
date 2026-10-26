"""Local verified public listings, with fail-closed operator-review provenance.

Only a trusted operator ingestion process may call record_review. There is no
merchant, buyer, model or public HTTP writer. Reviewers must supply canonical
identity, condition and a common delivery basis from evidence they have checked.
The function captures current facts; it does not discover or certify equivalence.
"""

from datetime import datetime
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import json
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select, func
from api.modules.catalog import service as catalog
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.catalog.precision import decimal_quantity, text
from api.modules.commerce.models import FulfilmentSettings
from api.modules.commerce.fulfilment_schemas import Terms
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from .comparisons import Comparison
from .comparison_models import CatalogEquivalenceReview as Review

MAX_CANDIDATES = 64


def _aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def _bounded(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Reviewed evidence requires bounded nonempty references")
    return value.strip()


def _facts(db, variant_id, unit_id):
    variant = db.get(CatalogVariant, variant_id)
    unit = db.get(CatalogUnit, unit_id) if unit_id else None
    product = db.get(CatalogProduct, variant.product_id) if variant else None
    store = db.get(Store, product.store_id) if product else None
    if not all((variant, unit, product, store)) or unit.variant_id != variant.id:
        return None
    fulfilment = db.get(FulfilmentSettings, store.id)
    # Delivery equivalence cannot be asserted before real merchant terms exist.
    if not fulfilment:
        return None
    try:
        terms = Terms.model_validate(fulfilment.config)
    except ValueError:
        return None
    pickup_known = terms.pickup.enabled and all(
        value is not None
        for value in (terms.pickup.fee_minor, terms.pickup.ready_within_days)
    )
    delivery_known = terms.delivery.enabled and all(
        value is not None
        for value in (
            terms.delivery.fee_minor,
            terms.delivery.dispatch_within_days,
            terms.delivery.estimated_min_days,
            terms.delivery.estimated_max_days,
        )
    )
    if not (pickup_known or delivery_known):
        return None
    from api.modules.media.service import trusted_gallery

    payload = {
        "gallery": [photo["id"] for photo in trusted_gallery(db, product)],
        "product": [
            str(product.id),
            product.name,
            product.description,
            product.image_url,
            product.category,
            product.attributes,
            product.quantity_kind,
            product.base_unit,
            product.currency,
        ],
        "variant": [str(variant.id), variant.attributes],
        "unit": [
            str(unit.id),
            unit.name,
            unit.description,
            text(unit.base_units_per_unit),
            text(unit.minimum_quantity),
            text(unit.increment),
        ],
        "store": [str(store.id), store.location],
        "fulfilment": [fulfilment.revision, fulfilment.config],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return product, variant, unit, store, digest


def record_review(
    db,
    *,
    variant_id: UUID,
    unit_id: UUID,
    canonical_key: str,
    condition_key: str,
    delivery_basis_key: str,
    operator_ref: str,
    evidence_ref: str,
    reviewed_at: datetime,
    expires_at: datetime,
):
    """Trusted operator-only append; never bind this directly to a user route.

    No expiry, identity, condition, shipping equivalence or authority is guessed.
    A later review supersedes all earlier reviews, including after revocation.
    """
    if not _aware(reviewed_at) or not _aware(expires_at) or expires_at <= reviewed_at:
        raise ValueError("Reviewed evidence requires explicit aware validity times")
    facts = _facts(db, variant_id, unit_id)
    if not facts:
        raise ValueError(
            "Review requires an existing selection and actual fulfilment terms"
        )
    row = Review(
        variant_id=variant_id,
        unit_id=unit_id,
        canonical_key=_bounded(canonical_key, 150),
        condition_key=_bounded(condition_key, 80),
        delivery_basis_key=_bounded(delivery_basis_key, 150),
        operator_ref=_bounded(operator_ref, 100),
        evidence_ref=_bounded(evidence_ref, 200),
        reviewed_at=reviewed_at,
        expires_at=expires_at,
        facts_hash=facts[-1],
    )
    db.add(row)
    db.flush()
    return row


def _current(db, review, as_of):
    if (
        not review
        or review.revoked_at is not None
        or review.reviewed_at > as_of
        or review.expires_at <= as_of
    ):
        return None
    facts = _facts(db, review.variant_id, review.unit_id)
    if not facts or facts[-1] != review.facts_hash:
        return None
    product, variant, unit, store, _ = facts
    if (
        product.state != "published"
        or not variant.active
        or not unit.active
        or store.deleted_at is not None
        or store.store_status != StoreStatus.ACTIVE
        or not store.accepting_orders
    ):
        return None
    return facts


def _quantity(base, factor):
    exact = Fraction(base) / Fraction(factor)
    with localcontext() as ctx:
        ctx.prec = 60
        quantity = Decimal(exact.numerator) / Decimal(exact.denominator)
    # Reject a recurring quotient or a conversion requiring hidden rounding.
    if Fraction(quantity) != exact:
        raise ValueError("No exact selling measure")
    return decimal_quantity(quantity)


class LocalCatalogComparison:
    def read(self, db, scope, *, as_of):
        if not _aware(as_of):
            raise ValueError("Comparison requires an aware observation time")
        target_review = db.scalar(
            select(Review)
            .where(Review.variant_id == scope.variant_id)
            .order_by(Review.reviewed_at.desc(), Review.id.desc())
            .limit(1)
        )
        target = _current(db, target_review, as_of)
        if not target:
            return None
        product, variant, unit, store, _ = target
        if (
            product.id != scope.product_id
            or store.id != scope.store_id
            or product.currency != scope.currency
        ):
            return None
        try:
            target_quantity = _quantity(scope.base_quantity, unit.base_units_per_unit)
            catalog.quote(db, product.id, variant.id, unit.id, target_quantity)
        except (ValueError, HTTPException):
            return None
        # Rank first, THEN filter keys: an expired/revoked/new identity review
        # must never resurrect an older matching attestation.
        latest = select(
            Review.id.label("id"),
            func.row_number()
            .over(
                partition_by=Review.variant_id,
                order_by=(Review.reviewed_at.desc(), Review.id.desc()),
            )
            .label("position"),
        ).subquery()
        candidates = db.scalars(
            select(Review)
            .join(latest, Review.id == latest.c.id)
            .join(CatalogVariant, CatalogVariant.id == Review.variant_id)
            .join(CatalogProduct, CatalogProduct.id == CatalogVariant.product_id)
            .where(
                latest.c.position == 1,
                Review.canonical_key == target_review.canonical_key,
                Review.condition_key == target_review.condition_key,
                Review.delivery_basis_key == target_review.delivery_basis_key,
                CatalogProduct.store_id != scope.store_id,
            )
            .order_by(CatalogProduct.id, Review.variant_id)
            .limit(MAX_CANDIDATES)
        )
        eligible = []
        for review in candidates:
            source = _current(db, review, as_of)
            if not source:
                continue
            other, other_variant, other_unit, other_store, _ = source
            if (
                other.currency != scope.currency
                or other.quantity_kind != product.quantity_kind
                or other.base_unit != product.base_unit
            ):
                continue
            try:
                quantity = _quantity(
                    scope.base_quantity, other_unit.base_units_per_unit
                )
                quote = catalog.quote(
                    db, other.id, other_variant.id, other_unit.id, quantity
                )
            except (ValueError, HTTPException):
                continue
            # Positive evidence is observed now from current public catalog,
            # not copied from a price cache or negotiated/private sales history.
            revision = hashlib.sha256(
                json.dumps(
                    [
                        str(target_review.id),
                        str(review.id),
                        product.version,
                        variant.version,
                        other.version,
                        other_variant.version,
                        quote["total_minor"],
                        text(scope.base_quantity),
                    ],
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
            eligible.append(
                Comparison(
                    scope,
                    other_store.id,
                    other.id,
                    other_variant.id,
                    quote["total_minor"],
                    as_of,
                    "catalog-reviewed:" + revision,
                    True,
                    True,
                    True,
                    True,
                    True,
                )
            )
        return (
            min(eligible, key=lambda row: (row.total_minor, str(row.source_variant_id)))
            if eligible
            else None
        )


LOCAL_COMPARISON = LocalCatalogComparison()
