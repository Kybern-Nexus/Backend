"""Immutable offers and explicit merchandise agreements.

Revision ID: p03a710dc452b
Revises: p01f812bc901a
"""

from alembic import op

revision = "p03a710dc452b"
down_revision = "p01f812bc901a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE negotiation_offers (
      id UUID PRIMARY KEY, negotiation_id UUID NOT NULL REFERENCES store_negotiation_sessions(id) ON DELETE CASCADE,
      client_id UUID NOT NULL, issuer_id UUID NOT NULL REFERENCES users(id), issuer_kind VARCHAR(16) NOT NULL CHECK(issuer_kind IN ('pricepal','seller')),
      decision_id UUID REFERENCES pricepal_decisions(id) ON DELETE CASCADE,
      review_id UUID REFERENCES store_seller_reviews(id) ON DELETE CASCADE,
      request JSONB NOT NULL, total_minor BIGINT NOT NULL CHECK(total_minor>0 AND total_minor<=9007199254740991),
      terms JSONB NOT NULL, fingerprint VARCHAR(64) NOT NULL, issued_epoch INTEGER NOT NULL CHECK(issued_epoch>0),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_offer_command UNIQUE(negotiation_id,client_id),
      CHECK((decision_id IS NULL) <> (review_id IS NULL)), CHECK(expires_at>created_at))""")
    op.execute(
        "CREATE INDEX ix_negotiation_offers_negotiation_id ON negotiation_offers(negotiation_id)"
    )
    op.execute("""CREATE TABLE negotiation_agreements (
      id UUID PRIMARY KEY, offer_id UUID NOT NULL UNIQUE REFERENCES negotiation_offers(id) ON DELETE CASCADE,
      negotiation_id UUID NOT NULL UNIQUE REFERENCES store_negotiation_sessions(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id), total_minor BIGINT NOT NULL CHECK(total_minor>0 AND total_minor<=9007199254740991),
      terms JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL)""")
    for table in ("negotiation_offers", "negotiation_agreements"):
        op.execute(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_conversation_record()"
        )


def downgrade():
    op.drop_table("negotiation_agreements")
    op.drop_table("negotiation_offers")
