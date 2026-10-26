"""Operator-reviewed canonical equivalence for trusted local public comparisons."""

from alembic import op

revision = "e01b20261025b"
down_revision = "e01a710de231f"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE catalog_equivalence_reviews (
        id UUID PRIMARY KEY,
        variant_id UUID NOT NULL REFERENCES catalog_variants(id) ON DELETE CASCADE,
        unit_id UUID REFERENCES catalog_units(id) ON DELETE SET NULL,
        canonical_key VARCHAR(150) NOT NULL,
        condition_key VARCHAR(80) NOT NULL,
        delivery_basis_key VARCHAR(150) NOT NULL,
        facts_hash VARCHAR(64) NOT NULL,
        operator_ref VARCHAR(100) NOT NULL,
        evidence_ref VARCHAR(200) NOT NULL,
        reviewed_at TIMESTAMPTZ NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        revoked_at TIMESTAMPTZ,
        CONSTRAINT ck_equivalence_expiry CHECK(expires_at>reviewed_at)
    )""")
    op.create_index(
        "ix_equivalence_latest",
        "catalog_equivalence_reviews",
        ["variant_id", "reviewed_at", "id"],
    )
    op.create_index(
        "ix_equivalence_keys",
        "catalog_equivalence_reviews",
        ["canonical_key", "condition_key", "delivery_basis_key"],
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM catalog_equivalence_reviews) THEN RAISE EXCEPTION 'Equivalence reviews exist; preserve provenance before downgrade'; END IF; END $$"
    )
    op.drop_table("catalog_equivalence_reviews")
