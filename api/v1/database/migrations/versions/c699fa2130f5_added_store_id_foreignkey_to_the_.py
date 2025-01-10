"""added store_id foreignkey to the products table

Revision ID: c699fa2130f5
Revises: 2bfa1b115554
Create Date: 2025-01-08 06:04:57.911921

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c699fa2130f5'
down_revision: Union[str, None] = '2bfa1b115554'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass