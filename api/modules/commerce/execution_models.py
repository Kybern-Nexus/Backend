"""Operational payout leases and immutable, provider-approved item release facts."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    DateTime,
    BigInteger,
    Numeric,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class PayoutDispatch(Base):
    __tablename__ = "commerce_payout_dispatch"
    payout_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payout_requests.id", ondelete="CASCADE"),
        primary_key=True,
    )
    phase = Column(String(24), nullable=False, default="queued")
    attempts = Column(Integer, nullable=False, default=0)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    recovery_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "phase IN ('queued','running','waiting_provider','lookup_required','needs_review','completed')",
            name="ck_payout_dispatch_phase",
        ),
        CheckConstraint("attempts>=0", name="ck_payout_dispatch_attempts"),
    )


class ItemRelease(Base):
    __tablename__ = "commerce_item_releases"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    epoch_id = Column(UUID(as_uuid=True), ForeignKey("commerce_net_release_bases.id"))
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    operation_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    coverage_version = Column(UUID(as_uuid=True), nullable=False)
    cumulative_quantity = Column(Numeric(24, 6), nullable=False)
    cumulative_minor = Column(BigInteger, nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_item_release_event"),
        UniqueConstraint("provider", "operation_id", name="uq_item_release_operation"),
        CheckConstraint(
            "cumulative_quantity>0 AND cumulative_quantity<=1000000000000 AND cumulative_minor>=0 AND amount_minor>=0 AND cumulative_minor<=9007199254740991 AND amount_minor<=cumulative_minor",
            name="ck_item_release_bounds",
        ),
    )


class ItemReleaseReceipt(Base):
    __tablename__ = "commerce_item_release_receipts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    release_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_releases.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_item_release_receipt_event"),
    )
