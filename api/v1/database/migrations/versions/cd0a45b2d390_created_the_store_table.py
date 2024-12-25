"""created the store table

Revision ID: cd0a45b2d390
Revises: 8cb825b7e37e
Create Date: 2024-12-24 14:58:40.684163

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cd0a45b2d390'
down_revision: Union[str, None] = '8cb825b7e37e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
