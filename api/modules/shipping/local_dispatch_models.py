"""ORM models for configurable local dispatch partners (e.g. Simbi Logistics) and zero-login rider links."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class ShippingLocalPartner(Base):
    __tablename__ = "shipping_local_partners"

    partner_code = Column(String(64), primary_key=True)
    display_name = Column(String(120), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    routing_mode = Column(String(16), nullable=False, default="fallback")
    whatsapp_phone = Column(String(24), nullable=True)
    support_phone = Column(String(24), nullable=True)
    state = Column(String(64), nullable=False, default="Ondo")
    pricing_mode = Column(String(16), nullable=False, default="flat")
    flat_rate_minor = Column(BigInteger, nullable=True)
    zones = Column(JSONB, nullable=False, default=list)
    default_eta = Column(String(120), nullable=False, default="Same day – 24 hours")
    updated_at = Column(DateTime(timezone=True), nullable=False)
    updated_by_admin_id = Column(
        UUID(as_uuid=True),
        ForeignKey("admin_users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "routing_mode IN ('primary','fallback')",
            name="ck_local_partner_routing_mode",
        ),
        CheckConstraint(
            "pricing_mode IN ('flat','zone')",
            name="ck_local_partner_pricing_mode",
        ),
        CheckConstraint(
            "flat_rate_minor IS NULL OR flat_rate_minor > 0",
            name="ck_local_partner_flat_rate_pos",
        ),
        CheckConstraint(
            "whatsapp_phone IS NULL OR whatsapp_phone ~ '^\\+[1-9][0-9]{7,14}$'",
            name="ck_local_partner_whatsapp_e164",
        ),
        CheckConstraint(
            "support_phone IS NULL OR support_phone ~ '^\\+[1-9][0-9]{7,14}$'",
            name="ck_local_partner_support_e164",
        ),
    )


class ShippingRiderLink(Base):
    __tablename__ = "shipping_rider_links"

    id = Column(UUID(as_uuid=True), primary_key=True)
    booking_id = Column(
        UUID(as_uuid=True),
        ForeignKey("shipping_bookings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    partner_code = Column(String(64), nullable=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    encrypted_token = Column(Text, nullable=False)
    rider_status = Column(String(24), nullable=False, default="awaiting_pickup")
    rider_name = Column(String(120), nullable=True)
    rider_phone = Column(String(32), nullable=True)
    delivery_note = Column(String(500), nullable=True)
    handover_code_verified = Column(Boolean, nullable=True)
    code_attempts = Column(Integer, nullable=False, default=0)
    picked_up_at = Column(DateTime(timezone=True), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    delivered_by_source = Column(String(32), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "rider_status IN ('awaiting_pickup','picked_up','delivered')",
            name="ck_rider_link_status",
        ),
        CheckConstraint(
            "code_attempts >= 0",
            name="ck_rider_link_code_attempts",
        ),
        CheckConstraint(
            "delivered_by_source IS NULL OR delivered_by_source IN ('rider_link','admin_verified')",
            name="ck_rider_link_delivered_source",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_rider_link_expiry",
        ),
        Index("ix_rider_links_booking_active", "booking_id", "revoked_at"),
    )
