"""Optional W3C context for diagnostic correlation; never business authority."""

from alembic import op
import sqlalchemy as sa

revision = "d53e8f2190b4"
down_revision = "c42d7e108fa3"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("outbox_events", "persisted_deadlines"):
        op.add_column(table, sa.Column("traceparent", sa.String(55), nullable=True))


def downgrade():
    for table in ("persisted_deadlines", "outbox_events"):
        op.drop_column(table, "traceparent")
