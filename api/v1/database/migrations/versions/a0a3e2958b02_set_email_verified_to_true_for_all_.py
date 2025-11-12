"""Set email_verified to true for all existing users

Revision ID: a0a3e2958b02
Revises: c3c9f56c2690
Create Date: 2025-10-31 09:38:40.871065

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a0a3e2958b02'
down_revision: Union[str, None] = 'c3c9f56c2690'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE users SET email_verified = true")


def downgrade() -> None:
    op.execute("UPDATE users SET email_verified = false")