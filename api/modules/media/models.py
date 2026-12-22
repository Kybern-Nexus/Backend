from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    DateTime,
    Integer,
    UniqueConstraint,
    CheckConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class MediaAsset(Base):
    __tablename__ = "catalog_media_assets"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_products.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    state = Column(String(16), nullable=False, default="public")
    upload_command_id = Column(UUID(as_uuid=True), nullable=True)
    upload_fingerprint = Column(String(64), nullable=True)
    __table_args__ = (
        UniqueConstraint(
            "product_id", "upload_command_id", name="uq_media_upload_command"
        ),
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProductPhoto(Base):
    """Explicit gallery membership; historical uploads are never inferred."""

    __tablename__ = "catalog_product_photos"
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_media_assets.id", ondelete="CASCADE"),
        primary_key=True,
    )
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id",
            ondelete="SET NULL",
            name="fk_catalog_product_photos_variant",
        ),
        nullable=True,
        index=True,
    )
    position = Column(Integer, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "position >= 0 AND position < 100", name="ck_product_photo_position"
        ),
    )
