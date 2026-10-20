"""Revocation remains consistent even when account security changes outside ORM helpers."""

from alembic import op

revision = "b97c2365d4f8"
down_revision = "a86b1254c3e7"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE FUNCTION revoke_browser_sessions_on_security_change() RETURNS trigger AS $$
    BEGIN
      IF NOT NEW.is_active OR NOT NEW.email_verified OR NEW.deleted_at IS NOT NULL
         OR NEW.hashed_password IS DISTINCT FROM OLD.hashed_password
         OR NEW.role IS DISTINCT FROM OLD.role THEN
        UPDATE browser_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = NEW.id;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER users_revoke_browser_sessions
      AFTER UPDATE OF is_active, email_verified, deleted_at, hashed_password, role ON users
      FOR EACH ROW EXECUTE FUNCTION revoke_browser_sessions_on_security_change()""")


def downgrade():
    op.execute("DROP TRIGGER users_revoke_browser_sessions ON users")
    op.execute("DROP FUNCTION revoke_browser_sessions_on_security_change()")
