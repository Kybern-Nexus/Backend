"""Separate admin identities while preserving legacy staff IDs and audit history."""

import sqlalchemy as sa
from alembic import op

revision = "a02b20261207"
down_revision = "a01m20261207"
branch_labels = depends_on = None


def prepare_identities():
    # The initial schema already has an admin_users table. Normalize it before
    # copying staff; never assume that has_table implies the new columns exist.
    op.execute("""CREATE TABLE IF NOT EXISTS admin_users (
      id UUID PRIMARY KEY,email VARCHAR(255) NOT NULL UNIQUE,first_name VARCHAR(100) NOT NULL,
      last_name VARCHAR(100) NOT NULL,role VARCHAR(64) NOT NULL DEFAULT 'Support Agent',
      password_hash VARCHAR(255) NOT NULL,is_active BOOLEAN NOT NULL DEFAULT true,
      created_at TIMESTAMPTZ NOT NULL,updated_at TIMESTAMPTZ NOT NULL);
      ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255) NOT NULL DEFAULT '';
      ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
      ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS marketplace_user_id UUID REFERENCES users(id);
      DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='admin_users' AND column_name='password') THEN
          UPDATE admin_users SET password_hash=password WHERE password_hash='' AND password IS NOT NULL;
          ALTER TABLE admin_users ALTER COLUMN password DROP NOT NULL;
        END IF;
        IF EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='admin_users' AND column_name='location') THEN
          ALTER TABLE admin_users ALTER COLUMN location DROP NOT NULL;
        END IF;
        IF EXISTS(SELECT 1 FROM admin_users GROUP BY lower(email) HAVING count(*)>1) THEN
          RAISE EXCEPTION 'Resolve duplicate normalized admin emails before migration';
        END IF;
        IF EXISTS(SELECT 1 FROM support_staff_grants g JOIN users u ON u.id=g.user_id
                  JOIN admin_users a ON lower(a.email)=lower(u.email) AND a.id<>u.id) THEN
          RAISE EXCEPTION 'Legacy staff identity conflicts with existing admin; explicit identity mapping required';
        END IF;
      END $$;
      ALTER TABLE admin_users ALTER COLUMN role DROP DEFAULT;
      ALTER TABLE admin_users ALTER COLUMN role TYPE VARCHAR(64) USING role::text;
      ALTER TABLE admin_users ALTER COLUMN role SET DEFAULT 'Support Agent';
      ALTER TABLE admin_users ALTER COLUMN email TYPE VARCHAR(255),ALTER COLUMN first_name TYPE VARCHAR(100),ALTER COLUMN last_name TYPE VARCHAR(100);
      UPDATE admin_users SET email=lower(email),updated_at=coalesce(updated_at,created_at,now());
      ALTER TABLE admin_users ALTER COLUMN updated_at SET NOT NULL;
      INSERT INTO admin_users(id,email,first_name,last_name,role,password_hash,is_active,created_at,updated_at,marketplace_user_id)
        SELECT u.id,lower(u.email),u.first_name,u.last_name,'Support Agent',coalesce(u.hashed_password,''),
               u.is_active AND u.deleted_at IS NULL,u.created_at,coalesce(u.updated_at,u.created_at,now()),u.id
        FROM users u JOIN support_staff_grants g ON g.user_id=u.id
        WHERE NOT EXISTS(SELECT 1 FROM admin_users a WHERE a.id=u.id);
      UPDATE admin_users a SET marketplace_user_id=u.id FROM users u
        WHERE a.marketplace_user_id IS NULL AND lower(a.email)=lower(u.email);
      CREATE UNIQUE INDEX IF NOT EXISTS ix_admin_users_email ON admin_users(email);""")


def upgrade():
    prepare_identities()
    op.execute("""CREATE TABLE IF NOT EXISTS admin_sessions (
      id UUID PRIMARY KEY,admin_user_id UUID NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
      token_digest VARCHAR(64) NOT NULL UNIQUE,csrf_nonce UUID NOT NULL,
      created_at TIMESTAMPTZ NOT NULL,expires_at TIMESTAMPTZ NOT NULL,idle_expires_at TIMESTAMPTZ NOT NULL,revoked_at TIMESTAMPTZ);
      CREATE INDEX IF NOT EXISTS ix_admin_sessions_admin_user_id ON admin_sessions(admin_user_id);
      CREATE UNIQUE INDEX IF NOT EXISTS ix_admin_sessions_token_digest ON admin_sessions(token_digest);
      INSERT INTO admin_sessions(id,admin_user_id,token_digest,csrf_nonce,created_at,expires_at,idle_expires_at,revoked_at)
        SELECT b.id,b.user_id,md5('retired:'||b.id::text)||md5('retired2:'||b.id::text),b.id,b.created_at,
               b.expires_at,b.idle_expires_at,now()
        FROM browser_sessions b JOIN support_staff_elevations e ON e.session_id=b.id
        JOIN admin_users a ON a.id=b.user_id
        WHERE NOT EXISTS(SELECT 1 FROM admin_sessions a WHERE a.id=b.id);""")
    # Tombstones above are permanently revoked, not migrated login credentials.
    for table, col, target in [
        ("support_staff_grants", "user_id", "admin_users"),
        ("support_staff_elevations", "session_id", "admin_sessions"),
        ("support_case_commands", "actor_id", "admin_users"),
    ]:
        for fk in sa.inspect(op.get_bind()).get_foreign_keys(table):
            if fk["constrained_columns"] == [col]:
                op.drop_constraint(fk["name"], table, type_="foreignkey")
        op.create_foreign_key(
            "fk_" + table + "_" + col + "_admin",
            table,
            target,
            [col],
            ["id"],
            ondelete="CASCADE" if table != "support_case_commands" else None,
        )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM admin_sessions) OR EXISTS(SELECT 1 FROM support_staff_grants) THEN RAISE EXCEPTION 'Retain admin identity and staff audit before downgrade'; END IF; END $$"
    )
    for table, col, target in [
        ("support_case_commands", "actor_id", "users"),
        ("support_staff_elevations", "session_id", "browser_sessions"),
        ("support_staff_grants", "user_id", "users"),
    ]:
        op.drop_constraint(
            "fk_" + table + "_" + col + "_admin", table, type_="foreignkey"
        )
        op.create_foreign_key(
            None,
            table,
            target,
            [col],
            ["id"],
            ondelete="CASCADE" if table != "support_case_commands" else None,
        )
    op.drop_table("admin_sessions")
    # admin_users predates this migration; never delete existing admin accounts.
