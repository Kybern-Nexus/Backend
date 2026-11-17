"""Correlate repeated successful OAuth callbacks to the exact issued session."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = 'c03c20261117c'
down_revision = 'c03b20261117b'
branch_labels = depends_on = None


def upgrade():
    op.add_column('browser_oauth_attempts', sa.Column('completed_session_id', pg.UUID(as_uuid=True)))
    op.create_foreign_key('fk_oauth_completed_session', 'browser_oauth_attempts', 'browser_sessions',
        ['completed_session_id'], ['id'], ondelete='SET NULL')


def downgrade():
    op.drop_constraint('fk_oauth_completed_session', 'browser_oauth_attempts', type_='foreignkey')
    op.drop_column('browser_oauth_attempts', 'completed_session_id')
