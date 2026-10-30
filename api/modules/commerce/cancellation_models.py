"""Immutable item cancellation scope and buyer/deadline decisions; never refunds."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    DateTime,
    Numeric,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class RequestCancellation(Base):
    __tablename__ = "commerce_cancellation_requests"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    mode = Column(String(24), nullable=False)
    reason = Column(String(500), nullable=False)
    requested_at = Column(DateTime(timezone=True), nullable=False)
    wait_until = Column(DateTime(timezone=True))
    deadline_event_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_fulfilment_lifecycle.id"), index=True
    )
    __table_args__ = (
        UniqueConstraint(
            "order_id", "client_id", name="uq_cancellation_request_command"
        ),
        CheckConstraint(
            "(mode='cancel_now' AND wait_until IS NULL) OR (mode='wait_for_seller' AND wait_until IS NOT NULL AND wait_until=requested_at+interval '24 hours')",
            name="ck_cancellation_wait",
        ),
        CheckConstraint(
            "char_length(trim(reason)) BETWEEN 3 AND 500", name="ck_cancellation_reason"
        ),
    )


class CancellationItem(Base):
    __tablename__ = "commerce_cancellation_items"
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_cancellation_requests.id", ondelete="CASCADE"),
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
            "quantity>0 AND quantity<=1000000000000", name="ck_cancellation_quantity"
        ),
    )


class CancellationDecision(Base):
    __tablename__ = "commerce_cancellation_decisions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_cancellation_requests.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    kind = Column(String(24), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "kind IN ('buyer_cancelled','wait_expired')",
            name="ck_cancellation_decision",
        ),
    )
