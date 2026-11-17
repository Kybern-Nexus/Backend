"""Backfill store discovery state and coordinates from location text."""
from alembic import op

revision = 'c03a20261117a'
down_revision = 'c02j20261114e'
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        UPDATE stores
        SET discovery_state = 'Ondo', latitude = 7.2571, longitude = 5.2058
        WHERE (discovery_state IS NULL OR latitude IS NULL)
          AND (lower(location) LIKE '%akure%' OR lower(location) LIKE '%ondo%' OR lower(address) LIKE '%akure%' OR lower(address) LIKE '%ondo%');

        UPDATE stores
        SET discovery_state = 'Lagos', latitude = 6.4549, longitude = 3.6046
        WHERE (discovery_state IS NULL OR latitude IS NULL)
          AND (lower(location) LIKE '%festac%' OR lower(address) LIKE '%festac%');

        UPDATE stores
        SET discovery_state = 'Lagos', latitude = 6.5244, longitude = 3.3792
        WHERE (discovery_state IS NULL OR latitude IS NULL)
          AND (lower(location) LIKE '%lagos%' OR lower(address) LIKE '%lagos%' OR lower(location) LIKE '%ikeja%' OR lower(address) LIKE '%ikeja%');

        UPDATE stores
        SET discovery_state = 'FCT', latitude = 9.0765, longitude = 7.3986
        WHERE (discovery_state IS NULL OR latitude IS NULL)
          AND (lower(location) LIKE '%abuja%' OR lower(address) LIKE '%abuja%' OR lower(location) LIKE '%fct%' OR lower(address) LIKE '%fct%');

        UPDATE stores
        SET discovery_state = 'Oyo', latitude = 7.3775, longitude = 3.9470
        WHERE (discovery_state IS NULL OR latitude IS NULL)
          AND (lower(location) LIKE '%ibadan%' OR lower(address) LIKE '%ibadan%' OR lower(location) LIKE '%oyo%' OR lower(address) LIKE '%oyo%');
    """)


def downgrade():
    pass
