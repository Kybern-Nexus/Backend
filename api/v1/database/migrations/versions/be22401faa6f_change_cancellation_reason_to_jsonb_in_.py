"""change cancellation reason to JSONB in the order model

Revision ID: be22401faa6f
Revises: 5da65af34b86
Create Date: 2025-04-27 17:18:08.763303

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'be22401faa6f'
down_revision: Union[str, None] = '5da65af34b86'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # First, alter using raw SQL with USING
    op.execute("""
        ALTER TABLE orders
        ALTER COLUMN cancellation_reason
        TYPE JSONB
        USING cancellation_reason::jsonb
    """)

def downgrade() -> None:
    op.alter_column('orders', 'cancellation_reason',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               type_=sa.TEXT(),
               existing_comment='Reason for order cancellation.',
               existing_nullable=True)
    # ### end Alembic commands ###