"""Persist provider payout fee quotes before explicit merchant confirmation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t03h20261124a"
down_revision = "t02f20261123a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payluk_payout_quotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "bank_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payluk_seller_banks.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("client_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reference", sa.String(80), nullable=False, unique=True),
        sa.Column("credential_scope", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("fee_minor", sa.BigInteger()),
        sa.Column("provider_id", sa.String(24)),
        sa.Column("version", sa.String(64)),
        sa.Column("encrypted_record", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "payout_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("commerce_payout_requests.id", ondelete="RESTRICT"),
            unique=True,
        ),
        sa.UniqueConstraint(
            "store_id", "client_id", name="uq_payluk_payout_quote_command"
        ),
        sa.CheckConstraint(
            "amount_minor>=100000 AND amount_minor<=9007199254740991 AND (fee_minor IS NULL OR (fee_minor>=0 AND amount_minor::numeric+fee_minor<=9007199254740991)) AND state IN ('unknown','quoted','review','consumed') AND expires_at>created_at",
            name="ck_payluk_payout_quote",
        ),
    )
    op.execute("""
    CREATE FUNCTION guard_payluk_payout_quote() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.store_id,NEW.user_id,NEW.bank_id,NEW.client_id,NEW.reference,
             NEW.credential_scope,NEW.amount_minor,NEW.created_at,NEW.expires_at)
         IS DISTINCT FROM
         ROW(OLD.id,OLD.store_id,OLD.user_id,OLD.bank_id,OLD.client_id,OLD.reference,
             OLD.credential_scope,OLD.amount_minor,OLD.created_at,OLD.expires_at) THEN
        RAISE EXCEPTION 'Payout quote binding is immutable';
      END IF;
      IF OLD.state <> 'unknown' AND ROW(NEW.fee_minor,NEW.provider_id,NEW.version,NEW.encrypted_record)
          IS DISTINCT FROM ROW(OLD.fee_minor,OLD.provider_id,OLD.version,OLD.encrypted_record) THEN
        RAISE EXCEPTION 'Confirmed payout fee evidence is immutable';
      END IF;
      IF NOT (NEW.state=OLD.state OR (OLD.state='unknown' AND NEW.state IN ('quoted','review'))
          OR (OLD.state='quoted' AND NEW.state='consumed'))
          OR (OLD.payout_id IS NOT NULL AND NEW.payout_id IS DISTINCT FROM OLD.payout_id)
          OR (NEW.payout_id IS NOT NULL AND NEW.state <> 'consumed') THEN
        RAISE EXCEPTION 'Invalid payout quote transition';
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER guard_payluk_payout_quote BEFORE UPDATE ON payluk_payout_quotes
      FOR EACH ROW EXECUTE FUNCTION guard_payluk_payout_quote();
    """)


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_payout_quotes) THEN RAISE EXCEPTION 'Archive payout fee consent evidence before downgrade'; END IF; END $$"
    )
    op.drop_table("payluk_payout_quotes")
    op.execute("DROP FUNCTION IF EXISTS guard_payluk_payout_quote()")
