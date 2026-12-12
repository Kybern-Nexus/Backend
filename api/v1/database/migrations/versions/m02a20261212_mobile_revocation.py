"""Revoke native sessions on every account security change, including direct SQL."""

from alembic import op

revision = "m02a20261212"
down_revision = "m01a20261210"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE FUNCTION revoke_mobile_sessions_on_security_change() RETURNS trigger AS $$
    BEGIN
      IF NOT NEW.is_active OR NOT NEW.email_verified OR NEW.deleted_at IS NOT NULL
         OR NEW.hashed_password IS DISTINCT FROM OLD.hashed_password
         OR NEW.role IS DISTINCT FROM OLD.role THEN
        UPDATE mobile_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = NEW.id;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER users_revoke_mobile_sessions
      AFTER UPDATE OF is_active, email_verified, deleted_at, hashed_password, role ON users
      FOR EACH ROW EXECUTE FUNCTION revoke_mobile_sessions_on_security_change()""")
    # Existing native credentials predate complete security-change tracking.
    # Reauthenticate once so previously compromised credentials cannot survive.
    op.execute("UPDATE mobile_sessions SET revoked_at = COALESCE(revoked_at, now())")


def downgrade():
    op.execute("DROP TRIGGER users_revoke_mobile_sessions ON users")
    op.execute("DROP FUNCTION revoke_mobile_sessions_on_security_change()")
