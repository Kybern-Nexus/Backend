"""Frozen paid-order fulfilment scope and append-only seller-reported activity."""

from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class OrderFulfilment(Base):
    __tablename__ = "commerce_order_fulfilments"
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        primary_key=True,
    )
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    method = Column(String(16), nullable=False)
    state = Column(String(24), nullable=False, default="preparing")
    revision = Column(Integer, nullable=False, default=0)
    paid_at = Column(DateTime(timezone=True), nullable=False)
    action_due_at = Column(DateTime(timezone=True), nullable=False)
    terms = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "method IN ('pickup','delivery')", name="ck_order_fulfilment_method"
        ),
        CheckConstraint(
            "state IN ('preparing','packed','dispatched')",
            name="ck_order_fulfilment_state",
        ),
        CheckConstraint("revision>=0", name="ck_order_fulfilment_revision"),
        CheckConstraint(
            "action_due_at>paid_at AND EXTRACT(EPOCH FROM action_due_at-paid_at)<=604800",
            name="ck_order_fulfilment_promise",
        ),
        Index("ix_order_fulfilment_due", "state", "action_due_at", "order_id"),
    )


class FulfilmentItem(Base):
    __tablename__ = "commerce_fulfilment_items"
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_order_fulfilments.order_id", ondelete="CASCADE"),
        primary_key=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    quantity = Column(Numeric(24, 6), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "quantity>0 AND quantity<=1000000000000", name="ck_fulfilment_item_quantity"
        ),
    )


class FulfilmentEvent(Base):
    __tablename__ = "commerce_fulfilment_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_order_fulfilments.order_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    kind = Column(String(24), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    data = Column(JSONB, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_fulfilment_command"),
        UniqueConstraint("order_id", "kind", name="uq_fulfilment_stage"),
        CheckConstraint(
            "kind IN ('payment_confirmed','packed','dispatched')",
            name="ck_fulfilment_event_kind",
        ),
    )


class FulfilmentControl(Base):
    """Locked operational projection; immutable evidence lives in LifecycleEvent."""

    __tablename__ = "commerce_fulfilment_controls"
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_order_fulfilments.order_id", ondelete="CASCADE"),
        primary_key=True,
    )
    revision = Column(Integer, nullable=False, default=0)
    code_digest = Column(String(64))
    code_expires_at = Column(DateTime(timezone=True))
    code_issued_at = Column(DateTime(timezone=True))
    failed_attempts = Column(Integer, nullable=False, default=0)
    verify_locked_until = Column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "revision>=0 AND failed_attempts>=0", name="ck_fulfilment_control_budget"
        ),
    )


class LifecycleEvent(Base):
    __tablename__ = "commerce_fulfilment_lifecycle"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_order_fulfilments.order_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    sequence = Column(Integer, nullable=False)
    kind = Column(String(32), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    data = Column(JSONB, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "order_id", "client_id", name="uq_fulfilment_lifecycle_command"
        ),
        UniqueConstraint("order_id", "sequence"),
        CheckConstraint("sequence>0", name="ck_fulfilment_lifecycle_sequence"),
        Index(
            "uq_fulfilment_once",
            "order_id",
            "kind",
            unique=True,
            postgresql_where=text(
                "kind IN ('ready','notice','cancel_requested','handover_verified')"
            ),
        ),
        CheckConstraint(
            "kind IN ('ready','notice','extension_proposed','extension_accepted','extension_declined','cancel_requested','code_issued','handover_verified','carrier_delivered')",
            name="ck_fulfilment_lifecycle_kind",
        ),
    )
