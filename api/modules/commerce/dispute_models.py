"""Immutable formal item claims and private party statements; no automatic outcome."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    Text,
    ForeignKey,
    DateTime,
    Numeric,
    BigInteger,
    Integer,
    Boolean,
    UniqueConstraint,
    CheckConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class DisputeCase(Base):
    __tablename__ = "commerce_item_disputes"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False
    )
    reference = Column(String(32), nullable=False, unique=True)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    reason = Column(String(24), nullable=False)
    opened_at = Column(DateTime(timezone=True), nullable=False)
    escalation_due_at = Column(DateTime(timezone=True), nullable=False)
    financial_review_required = Column(Boolean, nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_dispute_open_command"),
        CheckConstraint(
            "reason IN ('missing','incorrect','damaged','misrepresented','change_of_mind')",
            name="ck_dispute_reason",
        ),
        CheckConstraint(
            "escalation_due_at=opened_at+interval '48 hours'",
            name="ck_dispute_original_clock",
        ),
        Index("ix_dispute_store_buyer", "store_id", "buyer_id", "opened_at"),
    )


class DisputeItem(Base):
    __tablename__ = "commerce_dispute_items"
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    quantity = Column(Numeric(24, 6), nullable=False)
    required_hold_minor = Column(BigInteger, nullable=False)
    held_minor = Column(BigInteger, nullable=False)
    shortfall_minor = Column(BigInteger, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "quantity>0 AND quantity<=1000000000000", name="ck_dispute_quantity"
        ),
        CheckConstraint(
            "held_minor>=0 AND shortfall_minor>=0 AND required_hold_minor=held_minor+shortfall_minor AND required_hold_minor<=9007199254740991",
            name="ck_dispute_hold_conservation",
        ),
    )


class DisputeEntry(Base):
    __tablename__ = "commerce_dispute_entries"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    sequence = Column(Integer, nullable=False)
    kind = Column(String(24), nullable=False)
    ciphertext = Column(Text)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_dispute_entry_command"),
        UniqueConstraint("case_id", "sequence", name="uq_dispute_entry_sequence"),
        CheckConstraint(
            "sequence>0 AND kind IN ('opened','statement','support_requested','auto_escalated')",
            name="ck_dispute_entry_kind",
        ),
        CheckConstraint(
            "(kind='auto_escalated' AND actor_id IS NULL) OR (kind<>'auto_escalated' AND actor_id IS NOT NULL)",
            name="ck_dispute_entry_actor",
        ),
    )
