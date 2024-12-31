"""created the store table

Revision ID: 47f2a390a7cc
Revises: c997d1146d92
Create Date: 2024-12-24 15:11:59.586621

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '47f2a390a7cc'
down_revision: Union[str, None] = 'c997d1146d92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
