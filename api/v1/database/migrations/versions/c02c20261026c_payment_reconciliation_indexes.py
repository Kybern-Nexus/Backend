"""Bound payment result scans and enforce canonical receipt facts."""

from alembic import op

revision = "c02c20261026c"
down_revision = "c02b20261026b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_payment_attempt_due",
        "commerce_payment_attempts",
        ["state", "expires_at", "id"],
    )
    op.create_index(
        "ix_payment_receipt_charge",
        "commerce_payment_receipts",
        ["provider", "charge_id"],
    )
    op.create_check_constraint(
        "ck_payment_receipt_outcome",
        "commerce_payment_receipts",
        "outcome IN ('captured','failed','refunded')",
    )
    op.create_check_constraint(
        "ck_payment_receipt_amount",
        "commerce_payment_receipts",
        "amount_minor>=0 AND amount_minor<=9007199254740991",
    )


def downgrade():
    op.drop_constraint(
        "ck_payment_receipt_amount", "commerce_payment_receipts", type_="check"
    )
    op.drop_constraint(
        "ck_payment_receipt_outcome", "commerce_payment_receipts", type_="check"
    )
    op.drop_index("ix_payment_receipt_charge", table_name="commerce_payment_receipts")
    op.drop_index("ix_payment_attempt_due", table_name="commerce_payment_attempts")
