"""created the store table

Revision ID: c997d1146d92
Revises: cd0a45b2d390
Create Date: 2024-12-24 15:00:50.910234

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c997d1146d92'
down_revision: Union[str, None] = 'cd0a45b2d390'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
