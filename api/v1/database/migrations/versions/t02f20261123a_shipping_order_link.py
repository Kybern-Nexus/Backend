"""Link Shipbubble bookings to MartsPlaza checkout orders."""

from alembic import op

revision = "t02f20261123a"
down_revision = "t02e20261119d"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE shipping_bookings ADD COLUMN IF NOT EXISTS order_id UUID REFERENCES commerce_checkout_orders(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_shipping_booking_order ON shipping_bookings(order_id)"
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_shipping_booking_order")
    op.execute("ALTER TABLE shipping_bookings DROP COLUMN IF EXISTS order_id")
