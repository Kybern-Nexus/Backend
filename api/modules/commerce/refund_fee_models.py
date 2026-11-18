"""Immutable provider-verified collection evidence and buyer refund disclosures."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class CommissionCollection(Base):
    __tablename__ = "commerce_commission_collections"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    reference = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    collected_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "provider", "reference", name="uq_commission_collection_reference"
        ),
        CheckConstraint(
            "amount_minor>0 AND amount_minor<=9007199254740991",
            name="ck_commission_collection_amount",
        ),
    )


class RefundFeeConsent(Base):
    __tablename__ = "commerce_refund_fee_consents"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_checkout_orders.id"), nullable=False
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    source_kind = Column(String(24), nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    version = Column(String(36), nullable=False)
    plan = Column(JSONB, nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "source_kind",
            "source_id",
            "version",
            name="uq_refund_fee_consent_version",
        ),
    )
