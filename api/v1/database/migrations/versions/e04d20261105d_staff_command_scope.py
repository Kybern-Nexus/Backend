"""Staff evidence snapshots retain stable domain-command retry versions."""

from alembic import op

revision = "e04d20261105d"
down_revision = "e04c20261105c"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE support_case_commands (
      client_id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id),kind VARCHAR(16) NOT NULL CHECK(kind IN ('decision','review')),
      fingerprint VARCHAR(64) NOT NULL,core_version UUID NOT NULL,created_at TIMESTAMPTZ NOT NULL)""")
    op.execute("CREATE INDEX ix_support_command_case ON support_case_commands(case_id)")
    op.execute("""CREATE FUNCTION guard_staff_command() RETURNS trigger AS $$ BEGIN
      IF TG_OP='DELETE' AND NOT EXISTS(SELECT 1 FROM commerce_item_disputes WHERE id=OLD.case_id) THEN RETURN OLD; END IF;
      RAISE EXCEPTION 'Staff command receipt is immutable';END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_staff_command BEFORE UPDATE OR DELETE ON support_case_commands FOR EACH ROW EXECUTE FUNCTION guard_staff_command()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM support_case_commands) THEN RAISE EXCEPTION 'Retain staff command audit before rollback'; END IF; END $$"
    )
    op.execute("DROP TABLE support_case_commands")
    op.execute("DROP FUNCTION guard_staff_command()")
