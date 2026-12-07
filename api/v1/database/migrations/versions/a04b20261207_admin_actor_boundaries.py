"""Reconcile deployed admin identities and keep staff/participant actors distinct."""

from importlib import import_module

from alembic import op

revision = "a04b20261207"
down_revision = "a03b20261207"
branch_labels = depends_on = None


def upgrade():
    import_module(
        "api.v1.database.migrations.versions.a02b20261207_admin_users_table"
    ).prepare_identities()
    op.execute("""ALTER TABLE commerce_dispute_human_events ADD COLUMN staff_actor_id UUID REFERENCES admin_users(id);
      ALTER TABLE commerce_finance_case_events ADD COLUMN staff_actor_id UUID REFERENCES admin_users(id);
      ALTER TABLE commerce_dispute_human_events DROP CONSTRAINT ck_human_event_actor;
      ALTER TABLE commerce_dispute_human_events ADD CONSTRAINT ck_human_event_actor CHECK(
        (kind='window_elapsed' AND actor_id IS NULL AND staff_actor_id IS NULL AND reason_ciphertext IS NULL)
        OR (kind='review_requested' AND actor_id IS NOT NULL AND staff_actor_id IS NULL AND reason_ciphertext IS NOT NULL)
        OR (kind IN ('decision','review_accepted','review_rejected') AND reason_ciphertext IS NOT NULL
            AND ((actor_id IS NOT NULL AND staff_actor_id IS NULL) OR (actor_id IS NULL AND staff_actor_id IS NOT NULL))));
      CREATE FUNCTION guard_admin_case_conflict() RETURNS trigger AS $$ BEGIN
        IF NEW.staff_actor_id IS NOT NULL AND EXISTS(
          SELECT 1 FROM admin_users a JOIN commerce_item_disputes d ON d.id=NEW.case_id JOIN stores s ON s.id=d.store_id
          WHERE a.id=NEW.staff_actor_id AND a.marketplace_user_id IN (d.buyer_id,s.owner_id))
          THEN RAISE EXCEPTION 'Staff participant conflict'; END IF;
        RETURN NEW; END; $$ LANGUAGE plpgsql;
      CREATE TRIGGER guard_native_admin_case BEFORE INSERT ON commerce_dispute_human_events
        FOR EACH ROW EXECUTE FUNCTION guard_admin_case_conflict();""")


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_dispute_human_events WHERE staff_actor_id IS NOT NULL) OR EXISTS(SELECT 1 FROM commerce_finance_case_events WHERE staff_actor_id IS NOT NULL) THEN RAISE EXCEPTION 'Retain native admin audit'; END IF; END $$"
    )
    op.execute("""DROP TRIGGER guard_native_admin_case ON commerce_dispute_human_events;
      DROP FUNCTION guard_admin_case_conflict();
      ALTER TABLE commerce_dispute_human_events DROP CONSTRAINT ck_human_event_actor;
      ALTER TABLE commerce_dispute_human_events ADD CONSTRAINT ck_human_event_actor CHECK(
        (kind='window_elapsed' AND actor_id IS NULL AND reason_ciphertext IS NULL)
        OR (kind<>'window_elapsed' AND actor_id IS NOT NULL AND reason_ciphertext IS NOT NULL));
      ALTER TABLE commerce_dispute_human_events DROP COLUMN staff_actor_id;
      ALTER TABLE commerce_finance_case_events DROP COLUMN staff_actor_id;""")
