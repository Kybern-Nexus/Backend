"""OAuth state, guest continuity and one current store per owner."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "f75a0143b2d6"
down_revision = "e64f9032a1c5"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "browser_oauth_attempts",
        sa.Column("state_digest", sa.String(64), primary_key=True),
        sa.Column("browser_digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "browser_oauth_identities",
        sa.Column("subject", sa.String(255), primary_key=True),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
            unique=True,
        ),
    )
    op.create_table(
        "browser_security_actions",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column(
            "user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_browser_security_actions_user_id", "browser_security_actions", ["user_id"]
    )
    op.create_table(
        "identity_carts",
        sa.Column("owner_id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("items", pg.JSONB(), nullable=False),
    )
    op.add_column(
        "anonymous_sessions",
        sa.Column("linked_user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id")),
    )
    op.add_column(
        "anonymous_sessions", sa.Column("linked_at", sa.DateTime(timezone=True))
    )
    op.create_index(
        "uq_store_current_owner",
        "stores",
        ["owner_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.add_column(
        "stores",
        sa.Column(
            "merchant_presence", sa.String(16), nullable=False, server_default="away"
        ),
    )
    op.add_column(
        "stores",
        sa.Column(
            "accepting_orders", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )
    op.add_column(
        "stores",
        sa.Column(
            "business_hours",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "stores",
        sa.Column(
            "verification_state",
            sa.String(24),
            nullable=False,
            server_default="unverified",
        ),
    )


def downgrade():
    for name in [
        "merchant_presence",
        "verification_state",
        "business_hours",
        "accepting_orders",
    ]:
        op.drop_column("stores", name)
    op.drop_index("uq_store_current_owner", table_name="stores")
    op.drop_column("anonymous_sessions", "linked_at")
    op.drop_constraint(
        "anonymous_sessions_linked_user_id_fkey",
        "anonymous_sessions",
        type_="foreignkey",
    )
    op.drop_column("anonymous_sessions", "linked_user_id")
    op.drop_table("identity_carts")
    op.drop_table("browser_security_actions")
    op.drop_table("browser_oauth_identities")
    op.drop_table("browser_oauth_attempts")
