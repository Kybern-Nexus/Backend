from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class ShippingOperation(Base):
    __tablename__ = "shipping_operations"
    id = Column(UUID(as_uuid=True), primary_key=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    kind = Column(String(16), nullable=False)
    environment = Column(String(8), nullable=False, default="sandbox")
    scope = Column(String(64), nullable=False)
    digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    encrypted_request = Column(Text, nullable=False)
    encrypted_response = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("actor_id", "client_id", name="uq_shipping_sandbox_command"),
        CheckConstraint(
            "kind IN ('address','quote') AND state IN ('submitting','complete','unknown','rejected','review')",
            name="ck_shipping_sandbox_operation",
        ),
        CheckConstraint(
            "expires_at>created_at AND (state!='complete' OR encrypted_response IS NOT NULL)",
            name="ck_shipping_sandbox_evidence",
        ),
    )


class ShippingBudget(Base):
    __tablename__ = "shipping_provider_budgets"
    scope = Column(String(64), primary_key=True)
    next_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    categories = Column(JSONB)
    categories_until = Column(DateTime(timezone=True))


class ShippingBooking(Base):
    __tablename__ = "shipping_bookings"
    id = Column(UUID(as_uuid=True), primary_key=True)
    environment = Column(String(8), nullable=False)
    quote_id = Column(
        UUID(as_uuid=True),
        ForeignKey("shipping_operations.id"),
        nullable=False,
        unique=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    option_id = Column(UUID(as_uuid=True), nullable=False)
    scope = Column(String(64), nullable=False)
    digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    provider_id = Column(String(100))
    encrypted_request = Column(Text, nullable=False)
    encrypted_response = Column(Text)
    encrypted_latest = Column(Text)
    read_claim = Column(UUID(as_uuid=True))
    created_at = Column(DateTime(timezone=True), nullable=False)
    checked_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("scope", "provider_id", name="uq_shipping_sandbox_shipment"),
        Index("ix_shipping_booking_tracking_scope", "scope", "created_at"),
        UniqueConstraint("actor_id", "client_id", name="uq_shipping_booking_command"),
        CheckConstraint(
            "state IN ('submitting','submitted','verified','unknown','rejected','review')",
            name="ck_shipping_booking_state",
        ),
    )


class ShippingBookingRead(Base):
    __tablename__ = "shipping_booking_reads"
    id = Column(UUID(as_uuid=True), primary_key=True)
    booking_id = Column(
        UUID(as_uuid=True), ForeignKey("shipping_bookings.id"), nullable=False
    )
    created_at = Column(DateTime(timezone=True), nullable=False)
    outcome = Column(String(16), nullable=False)
    encrypted_response = Column(Text)


class ShippingTrackingCursor(Base):
    __tablename__ = "shipping_tracking_cursors"
    booking_id = Column(
        UUID(as_uuid=True), ForeignKey("shipping_bookings.id"), primary_key=True
    )
    state = Column(String(16), nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    notified_at = Column(DateTime(timezone=True))
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    event_id = Column(UUID(as_uuid=True), ForeignKey("outbox_events.id"))
    failures = Column(Integer, nullable=False, default=0)
    checked_at = Column(DateTime(timezone=True))
    succeeded_at = Column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_shipping_tracking_due", "due_at", "state"),
        CheckConstraint(
            "state IN ('queued','reading','idle') AND failures>=0",
            name="ck_shipping_tracking_cursor",
        ),
    )


class ShippingWebhookIntake(Base):
    __tablename__ = "shipping_webhook_intake"
    id = Column(UUID(as_uuid=True), primary_key=True)
    scope = Column(String(64), nullable=False)
    environment = Column(String(8), nullable=False)
    digest = Column(String(64), nullable=False)
    event = Column(String(96), nullable=False)
    provider_id = Column(String(100))
    booking_id = Column(UUID(as_uuid=True), ForeignKey("shipping_bookings.id"))
    state = Column(String(16), nullable=False)
    encrypted_payload = Column(Text, nullable=False)
    duplicates = Column(Integer, nullable=False, default=0)
    received_at = Column(DateTime(timezone=True), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("scope", "digest", name="uq_shipping_webhook_delivery"),
        Index("ix_shipping_webhook_reference", "scope", "provider_id"),
        CheckConstraint(
            "state IN ('matched','unmatched','ignored') AND duplicates>=0",
            name="ck_shipping_webhook_state",
        ),
    )


class ShippingStoreSettings(Base):
    __tablename__ = "store_shipping_settings"
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(Integer, nullable=False, default=0)
    config = Column(JSONB, nullable=False)
    __table_args__ = (CheckConstraint("revision>=0", name="ck_store_shipping_revision"),)


class ShippingCancellation(Base):
    """One irreversible submission fence per original courier label."""

    __tablename__ = "shipping_cancellations"
    booking_id = Column(UUID(as_uuid=True), ForeignKey("shipping_bookings.id", ondelete="CASCADE"), primary_key=True)
    order_id = Column(UUID(as_uuid=True), nullable=False)
    scope = Column(String(64), nullable=False)
    provider_id = Column(String(100), nullable=False)
    state = Column(String(16), nullable=False)
    reason = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    submitted_at = Column(DateTime(timezone=True))
    checked_at = Column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_shipping_cancellation_scope", "scope", "state"),
        CheckConstraint("state IN ('submitting','waiting','unknown','confirmed','review')", name="ck_shipping_cancellation_state"),
        CheckConstraint("state NOT IN ('submitting','waiting','unknown') OR submitted_at IS NOT NULL", name="ck_shipping_cancellation_fence"),
    )
