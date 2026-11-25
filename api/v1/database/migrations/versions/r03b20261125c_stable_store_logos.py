"""Recover owned store logos and remove deployment hosts from persisted references."""

from alembic import op

revision = "r03b20261125c"
down_revision = "r03a20261125b"
branch_labels = None
depends_on = None


def upgrade():
    # This is a one-time data repair, not a relaxed runtime origin allowlist.
    # Match the full generated route and verify the actual owned public logo.
    # No hostname is fetched or copied into a new public response.
    op.execute("""
        UPDATE stores AS s
        SET logo_url = '/api/v1/media/public/' || a.id::text || '/768.webp'
        FROM catalog_media_assets AS a
        WHERE a.store_id = s.id
          AND a.product_id IS NULL
          AND a.state = 'public'
          AND s.deleted_at IS NULL
          AND s.logo_url ~ '^https?://[^/?#@]+/api/v1/media/public/[a-f0-9-]{36}/768[.]webp$'
          AND substring(s.logo_url FROM '/api/v1/media/public/([a-f0-9-]{36})/768[.]webp$') = a.id::text
    """)


def downgrade():
    # Paths remain valid media references; the obsolete host cannot be recovered
    # safely or inferred from the environment of a later rollback.
    pass
