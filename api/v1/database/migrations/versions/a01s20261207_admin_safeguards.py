"""Immutable recovery commands and provider-hold protection."""

from alembic import op

revision = "a01s20261207"
down_revision = "a04b20261207"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE admin_operator_commands (
      id UUID PRIMARY KEY, actor_id UUID NOT NULL REFERENCES admin_users(id), client_id UUID NOT NULL,
      action VARCHAR(40) NOT NULL, target_id UUID NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      reason VARCHAR(300) NOT NULL, result JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_admin_command UNIQUE(actor_id,client_id));
      CREATE TRIGGER immutable_admin_command BEFORE UPDATE OR DELETE ON admin_operator_commands
        FOR EACH ROW EXECUTE FUNCTION guard_payment_audit();
      CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
        IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM
           (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
          OR (OLD.financial_hold AND NOT NEW.financial_hold)
          OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
          THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;
        RETURN NEW; END; $$ LANGUAGE plpgsql;""")


def downgrade():
    from importlib import import_module

    previous = import_module(
        "api.v1.database.migrations.versions.a01b20261207_admin_finance_resolution"
    )
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM admin_operator_commands) THEN RAISE EXCEPTION 'Retain operator command audit'; END IF; END $$"
    )
    op.execute("DROP TABLE admin_operator_commands")
    op.execute(previous.UPGRADE_GUARD_FINANCE_CASE_SQL)
