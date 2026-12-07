"""Reconcile legacy admin_users columns with AdminUser model."""

from alembic import op

revision = "a03b20261207"
down_revision = "a02b20261207"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = 'admin_users' AND column_name = 'password_hash'
        ) THEN
            ALTER TABLE admin_users ADD COLUMN password_hash VARCHAR(255) NOT NULL DEFAULT '';
        END IF;

        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = 'admin_users' AND column_name = 'password'
        ) THEN
            ALTER TABLE admin_users ALTER COLUMN password DROP NOT NULL;
        END IF;

        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = 'admin_users' AND column_name = 'location'
        ) THEN
            ALTER TABLE admin_users ALTER COLUMN location DROP NOT NULL;
        END IF;

        ALTER TABLE admin_users
            ALTER COLUMN email TYPE VARCHAR(255),
            ALTER COLUMN first_name TYPE VARCHAR(100),
            ALTER COLUMN last_name TYPE VARCHAR(100),
            ALTER COLUMN role TYPE VARCHAR(64) USING role::text,
            ALTER COLUMN role SET DEFAULT 'Support Agent',
            ALTER COLUMN is_active SET DEFAULT true;

        UPDATE admin_users SET updated_at = COALESCE(updated_at, created_at, now()) WHERE updated_at IS NULL;
        ALTER TABLE admin_users ALTER COLUMN updated_at SET NOT NULL;
        END $$"""
    )


def downgrade():
    pass
