"""Explicit seller pricing need not fabricate a buyer review request.

Revision ID: p03b821ed563c
Revises: p03a710dc452b
"""

from alembic import op
from sqlalchemy import inspect

revision = "p03b821ed563c"
down_revision = "p03a710dc452b"
branch_labels = None
depends_on = None


def upgrade():
    # The previous unnamed PostgreSQL check receives a database-generated name.
    for check in inspect(op.get_bind()).get_check_constraints("negotiation_offers"):
        if "decision_id" in check["sqltext"] and "review_id" in check["sqltext"]:
            op.drop_constraint(check["name"], "negotiation_offers", type_="check")
    op.create_check_constraint(
        "ck_offer_source",
        "negotiation_offers",
        "(issuer_kind='pricepal' AND decision_id IS NOT NULL AND review_id IS NULL) OR (issuer_kind='seller' AND decision_id IS NULL)",
    )


def downgrade():
    # Direct seller rows intentionally prevent rollback to a schema unable to represent them.
    op.create_check_constraint(
        "ck_offer_source_previous",
        "negotiation_offers",
        "(decision_id IS NULL) <> (review_id IS NULL)",
    )
    op.drop_constraint("ck_offer_source", "negotiation_offers", type_="check")
