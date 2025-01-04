"""Update schema

Revision ID: ff64593ce965
Revises: 9b84a6ed659e
Create Date: 2025-01-04 07:34:49.353855

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ff64593ce965'
down_revision: Union[str, None] = '9b84a6ed659e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
