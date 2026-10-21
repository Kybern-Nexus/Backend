"""Record provider-reported tokens separately from conservative reservations."""

from alembic import op

revision = "p02c154ba896f"
down_revision = "p02b043af785e"
branch_labels = None
depends_on = None


def upgrade():
    for column in ("input_tokens", "output_tokens", "thinking_tokens"):
        op.execute(f"ALTER TABLE pricepal_model_invocations ADD COLUMN {column} INTEGER CHECK({column}>=0)")


def downgrade():
    for column in ("thinking_tokens", "output_tokens", "input_tokens"):
        op.drop_column("pricepal_model_invocations", column)
