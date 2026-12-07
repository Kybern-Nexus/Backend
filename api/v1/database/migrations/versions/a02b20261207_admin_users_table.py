"""Create separate admin_users and admin_sessions tables and repoint support FKs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a02b20261207"
down_revision = "a01m20261207"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("admin_users"):
        op.create_table(
            "admin_users",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("first_name", sa.String(100), nullable=False),
            sa.Column("last_name", sa.String(100), nullable=False),
            sa.Column("role", sa.String(64), nullable=False, server_default="Support Agent"),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True, if_not_exists=True)

    if not insp.has_table("admin_sessions"):
        op.create_table(
            "admin_sessions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "admin_user_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("admin_users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_digest", sa.String(64), nullable=False),
            sa.Column("csrf_nonce", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
    op.create_index("ix_admin_sessions_admin_user_id", "admin_sessions", ["admin_user_id"], if_not_exists=True)
    op.create_index("ix_admin_sessions_token_digest", "admin_sessions", ["token_digest"], unique=True, if_not_exists=True)

    # Repoint support_staff_grants, support_staff_elevations, and support_case_commands FKs
    # from users/browser_sessions to admin_users/admin_sessions.
    for table, col, target in [
        ("support_staff_grants", "user_id", "admin_users.id"),
        ("support_staff_elevations", "session_id", "admin_sessions.id"),
        ("support_case_commands", "actor_id", "admin_users.id"),
    ]:
        op.execute(
            f"""DO $$ DECLARE r RECORD; BEGIN
            FOR r IN (
                SELECT conname FROM pg_constraint
                WHERE conrelid = '{table}'::regclass
                  AND contype = 'f'
                  AND pg_get_constraintdef(oid) LIKE '%({col})%'
            ) LOOP
                EXECUTE format('ALTER TABLE {table} DROP CONSTRAINT %I', r.conname);
            END LOOP;
            END $$"""
        )
        op.create_foreign_key(
            f"fk_{table}_{col}_admin",
            table,
            target.split(".")[0],
            [col],
            [target.split(".")[1]],
            ondelete="CASCADE" if table != "support_case_commands" else None,
        )


def downgrade():
    for table, col, target in [
        ("support_case_commands", "actor_id", "users.id"),
        ("support_staff_elevations", "session_id", "browser_sessions.id"),
        ("support_staff_grants", "user_id", "users.id"),
    ]:
        op.drop_constraint(f"fk_{table}_{col}_admin", table, type_="foreignkey")
        op.create_foreign_key(
            None,
            table,
            target.split(".")[0],
            [col],
            [target.split(".")[1]],
            ondelete="CASCADE" if table != "support_case_commands" else None,
        )
    op.drop_index("ix_admin_sessions_token_digest", table_name="admin_sessions")
    op.drop_index("ix_admin_sessions_admin_user_id", table_name="admin_sessions")
    op.drop_table("admin_sessions")
    op.drop_index("ix_admin_users_email", table_name="admin_users")
    op.drop_table("admin_users")
