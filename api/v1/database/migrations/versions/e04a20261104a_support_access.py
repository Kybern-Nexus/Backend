"""Explicit staff grants, session MFA, assignment and immutable access audit."""

from alembic import op

revision = "e04a20261104a"
down_revision = "e02d20261030d"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE support_staff_grants (
      user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      state VARCHAR(16) NOT NULL CHECK(state IN ('invited','active','revoked')),
      permissions JSONB NOT NULL CHECK(jsonb_typeof(permissions)='array' AND jsonb_array_length(permissions) BETWEEN 1 AND 5 AND permissions <@ '["cases.read","cases.decide","cases.review","reviews.moderate","finance.reconcile"]'::jsonb),
      version INTEGER NOT NULL CHECK(version>0), secret_ciphertext TEXT, pending_ciphertext TEXT,
      pending_until TIMESTAMPTZ, last_counter BIGINT NOT NULL DEFAULT -1 CHECK(last_counter>=-1),
      failures INTEGER NOT NULL DEFAULT 0 CHECK(failures>=0), locked_until TIMESTAMPTZ,
      created_at TIMESTAMPTZ NOT NULL,
      CHECK(state!='active' OR secret_ciphertext IS NOT NULL),
      CHECK((pending_ciphertext IS NULL)=(pending_until IS NULL)))""")
    op.execute("""CREATE TABLE support_staff_elevations (
      session_id UUID PRIMARY KEY REFERENCES browser_sessions(id) ON DELETE CASCADE,
      user_id UUID NOT NULL REFERENCES support_staff_grants(user_id) ON DELETE CASCADE,
      grant_version INTEGER NOT NULL CHECK(grant_version>0), verified_at TIMESTAMPTZ NOT NULL,
      expires_at TIMESTAMPTZ NOT NULL CHECK(expires_at>verified_at AND expires_at<=verified_at+interval '1 hour'))""")
    op.execute(
        "CREATE INDEX ix_support_elevation_user ON support_staff_elevations(user_id)"
    )
    op.execute("""CREATE TABLE support_case_assignments (
      user_id UUID REFERENCES support_staff_grants(user_id) ON DELETE CASCADE,
      case_id UUID REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      assigned_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ,
      PRIMARY KEY(user_id,case_id))""")
    op.execute("""CREATE TABLE support_staff_audit (
      id UUID PRIMARY KEY,user_id UUID NOT NULL REFERENCES support_staff_grants(user_id) ON DELETE CASCADE,
      event VARCHAR(32) NOT NULL,operator_ref VARCHAR(160) NOT NULL,
      facts JSONB NOT NULL,occurred_at TIMESTAMPTZ NOT NULL)""")
    op.execute("CREATE INDEX ix_support_audit_user ON support_staff_audit(user_id)")
    op.execute("""CREATE FUNCTION guard_support_audit() RETURNS trigger AS $$ BEGIN
      IF TG_OP='DELETE' AND NOT EXISTS(SELECT 1 FROM support_staff_grants WHERE user_id=OLD.user_id) THEN RETURN OLD; END IF;
      RAISE EXCEPTION 'Support audit is immutable'; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_support_audit BEFORE UPDATE OR DELETE ON support_staff_audit FOR EACH ROW EXECUTE FUNCTION guard_support_audit()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM support_staff_grants) THEN RAISE EXCEPTION 'Retain staff authority and audit before rollback'; END IF; END $$"
    )
    for table in [
        "support_staff_audit",
        "support_case_assignments",
        "support_staff_elevations",
        "support_staff_grants",
    ]:
        op.execute("DROP TABLE " + table)
    op.execute("DROP FUNCTION guard_support_audit()")
