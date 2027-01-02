"""Add shipping_local_partners and shipping_rider_links tables for Simbi Logistics local dispatch."""

import json
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "m06a20270101"
down_revision = "m05a20261223"
branch_labels = depends_on = None

DEFAULT_ZONES = [
    {
        "name": "Akure Metro",
        "match_keywords": ["akure", "futa", "alagbaka", "ijapo", "oba ile"],
        "rate_minor": 150000,
        "eta": "Same day – 24 hours",
    },
    {
        "name": "Other Ondo Towns",
        "match_keywords": ["*"],
        "rate_minor": 250000,
        "eta": "1 – 2 days",
    },
]


def upgrade():
    op.create_table(
        "shipping_local_partners",
        sa.Column("partner_code", sa.String(64), primary_key=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("routing_mode", sa.String(16), nullable=False, server_default="fallback"),
        sa.Column("whatsapp_phone", sa.String(24), nullable=True),
        sa.Column("support_phone", sa.String(24), nullable=True),
        sa.Column("state", sa.String(64), nullable=False, server_default="Ondo"),
        sa.Column("pricing_mode", sa.String(16), nullable=False, server_default="flat"),
        sa.Column("flat_rate_minor", sa.BigInteger(), nullable=True),
        sa.Column(
            "zones",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "default_eta",
            sa.String(120),
            nullable=False,
            server_default="Same day – 24 hours",
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_by_admin_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("admin_users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "routing_mode IN ('primary','fallback')",
            name="ck_local_partner_routing_mode",
        ),
        sa.CheckConstraint(
            "pricing_mode IN ('flat','zone')",
            name="ck_local_partner_pricing_mode",
        ),
        sa.CheckConstraint(
            "flat_rate_minor IS NULL OR flat_rate_minor > 0",
            name="ck_local_partner_flat_rate_pos",
        ),
        sa.CheckConstraint(
            "whatsapp_phone IS NULL OR whatsapp_phone ~ '^\\+[1-9][0-9]{7,14}$'",
            name="ck_local_partner_whatsapp_e164",
        ),
        sa.CheckConstraint(
            "support_phone IS NULL OR support_phone ~ '^\\+[1-9][0-9]{7,14}$'",
            name="ck_local_partner_support_e164",
        ),
    )

    op.create_table(
        "shipping_rider_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("shipping_bookings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("partner_code", sa.String(64), nullable=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("encrypted_token", sa.Text(), nullable=False),
        sa.Column(
            "rider_status",
            sa.String(24),
            nullable=False,
            server_default="awaiting_pickup",
        ),
        sa.Column("rider_name", sa.String(120), nullable=True),
        sa.Column("rider_phone", sa.String(32), nullable=True),
        sa.Column("delivery_note", sa.String(500), nullable=True),
        sa.Column("handover_code_verified", sa.Boolean(), nullable=True),
        sa.Column("code_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("picked_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_by_source", sa.String(32), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "rider_status IN ('awaiting_pickup','picked_up','delivered')",
            name="ck_rider_link_status",
        ),
        sa.CheckConstraint("code_attempts >= 0", name="ck_rider_link_code_attempts"),
        sa.CheckConstraint(
            "delivered_by_source IS NULL OR delivered_by_source IN ('rider_link','admin_verified')",
            name="ck_rider_link_delivered_source",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_rider_link_expiry"),
    )
    op.create_index(
        "ix_shipping_rider_links_booking_id",
        "shipping_rider_links",
        ["booking_id"],
    )
    op.create_index(
        "ix_shipping_rider_links_order_id",
        "shipping_rider_links",
        ["order_id"],
    )
    op.create_index(
        "ix_rider_links_booking_active",
        "shipping_rider_links",
        ["booking_id", "revoked_at"],
    )

    now = datetime.now(timezone.utc)
    conn = op.get_bind()
    conn.execute(
        sa.text(
            """
            INSERT INTO shipping_local_partners (
                partner_code, display_name, enabled, routing_mode,
                whatsapp_phone, support_phone, state, pricing_mode,
                flat_rate_minor, zones, default_eta, updated_at
            ) VALUES (
                :partner_code, :display_name, :enabled, :routing_mode,
                NULL, NULL, :state, :pricing_mode,
                :flat_rate_minor, CAST(:zones AS jsonb), :default_eta, :updated_at
            )
            ON CONFLICT (partner_code) DO NOTHING
            """
        ),
        {
            "partner_code": "simbi_ondo",
            "display_name": "Simbi Logistics",
            # Pilot defaults (founder-approved): ₦1,500 flat, primary routing inside Ondo.
            # The WhatsApp number is set in Admin -> Local dispatch partners.
            "enabled": True,
            "routing_mode": "primary",
            "state": "Ondo",
            "pricing_mode": "flat",
            "flat_rate_minor": 150000,
            "zones": json.dumps(DEFAULT_ZONES),
            "default_eta": "Same day – 24 hours",
            "updated_at": now,
        },
    )


def downgrade():
    op.drop_index("ix_rider_links_booking_active", table_name="shipping_rider_links")
    op.drop_index("ix_shipping_rider_links_order_id", table_name="shipping_rider_links")
    op.drop_index("ix_shipping_rider_links_booking_id", table_name="shipping_rider_links")
    op.drop_table("shipping_rider_links")
    op.drop_table("shipping_local_partners")
