"""Internal, agreement-scoped stock holds; no payment or fulfilment authority."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    DateTime,
    Numeric,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class StockReservation(Base):
    __tablename__ = "commerce_stock_reservations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    agreement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("negotiation_agreements.id"),
        nullable=False,
        unique=True,
    )
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_variants.id", ondelete="CASCADE"),
        nullable=False,
    )
    quantity_base = Column(Numeric(24, 6), nullable=False)
    state = Column(String(16), nullable=False, default="active")
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "state IN ('active','released','expired','consumed')",
            name="ck_stock_reservation_state",
        ),
        CheckConstraint(
            "quantity_base>0 AND quantity_base<=1000000000000",
            name="ck_stock_reservation_quantity",
        ),
        CheckConstraint("expires_at>created_at", name="ck_stock_reservation_expiry"),
        Index("ix_stock_reservation_due", "state", "expires_at", "id"),
    )


class StockReservationEvent(Base):
    __tablename__ = "commerce_stock_reservation_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    reservation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_stock_reservations.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind = Column(String(16), nullable=False)
    reserved_after = Column(Numeric(24, 6), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("reservation_id", "kind", name="uq_stock_reservation_event"),
        CheckConstraint(
            "kind IN ('created','released','expired','consumed')",
            name="ck_stock_reservation_event_kind",
        ),
        CheckConstraint("reserved_after>=0", name="ck_stock_reservation_event_balance"),
    )
