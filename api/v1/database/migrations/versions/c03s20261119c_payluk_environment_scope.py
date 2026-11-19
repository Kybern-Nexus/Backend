"""Allow isolated test and live Payluk records without reclassifying history."""

import sqlalchemy as sa
from alembic import op

revision = "c03s20261119c"
down_revision = "t02d20261119b"
branch_labels = None
depends_on = None

SCOPES = (
    ("payluk_customer_bindings", "ck_payluk_binding_scope", ""),
    ("payluk_webhook_intake", "ck_payluk_intake_scope", ""),
    ("payluk_order_bindings", "ck_payluk_order_scope", ""),
    ("payluk_escrow_dispatches", "ck_payluk_escrow_scope", ""),
    ("buyer_wallet_credits", "ck_wallet_credit_scope", " AND amount_minor>0"),
)


def upgrade():
    for table, constraint, suffix in SCOPES:
        op.drop_constraint(constraint, table, type_="check")
        op.create_check_constraint(
            constraint, table,
            "environment IN ('test','live') AND merchant_id>0" + suffix,
        )


def downgrade():
    connection = op.get_bind()
    # Check every table before changing any constraint. Financial history must
    # never be relabeled, deleted or made incompatible by a schema rollback.
    for table, _, _ in SCOPES:
        if connection.scalar(sa.text(
            f"SELECT EXISTS (SELECT 1 FROM {table} WHERE environment='live')"
        )):
            raise RuntimeError("Live Payluk records prevent environment-scope downgrade")
    for table, constraint, suffix in SCOPES:
        op.drop_constraint(constraint, table, type_="check")
        op.create_check_constraint(
            constraint, table, "environment='test' AND merchant_id>0" + suffix,
        )
