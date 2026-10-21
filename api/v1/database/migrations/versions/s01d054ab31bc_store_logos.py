"""Store-owned logos reuse bounded managed image storage.

Revision ID: s01d054ab31bc
Revises: p01c943fa20ab
"""

from alembic import op

revision = "s01d054ab31bc"
down_revision = "p01c943fa20ab"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE catalog_media_assets DROP CONSTRAINT catalog_media_assets_store_id_fkey"
    )
    op.execute(
        "ALTER TABLE catalog_media_assets ADD CONSTRAINT catalog_media_assets_store_id_fkey FOREIGN KEY(store_id) REFERENCES stores(id) ON DELETE CASCADE"
    )
    op.execute("ALTER TABLE catalog_media_assets ALTER COLUMN product_id DROP NOT NULL")


def downgrade():
    # Do not silently discard store assets or invalidate linked store identities.
    op.execute("ALTER TABLE catalog_media_assets ALTER COLUMN product_id SET NOT NULL")
    op.execute(
        "ALTER TABLE catalog_media_assets DROP CONSTRAINT catalog_media_assets_store_id_fkey"
    )
    op.execute(
        "ALTER TABLE catalog_media_assets ADD CONSTRAINT catalog_media_assets_store_id_fkey FOREIGN KEY(store_id) REFERENCES stores(id)"
    )
