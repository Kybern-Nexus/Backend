"""create products table

Revision ID: fb19871ca749
Revises: b9f3ebb95f2c
Create Date: 2025-01-07 13:11:41.022940

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fb19871ca749'
down_revision: Union[str, None] = 'b9f3ebb95f2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass