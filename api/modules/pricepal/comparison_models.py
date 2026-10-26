"""Operator-reviewed equivalence facts; never merchant/buyer assertions or text matches."""

from uuid import uuid4
from sqlalchemy import Column, String, DateTime, ForeignKey, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class CatalogEquivalenceReview(Base):
    __tablename__ = "catalog_equivalence_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_variants.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_units.id", ondelete="SET NULL"),
        nullable=True,
    )
    canonical_key = Column(String(150), nullable=False)
    condition_key = Column(String(80), nullable=False)
    delivery_basis_key = Column(String(150), nullable=False)
    facts_hash = Column(String(64), nullable=False)
    operator_ref = Column(String(100), nullable=False)
    evidence_ref = Column(String(200), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_equivalence_latest", "variant_id", "reviewed_at", "id"),
        Index(
            "ix_equivalence_keys",
            "canonical_key",
            "condition_key",
            "delivery_basis_key",
        ),
        CheckConstraint("expires_at > reviewed_at", name="ck_equivalence_expiry"),
    )
