from uuid import uuid4
from sqlalchemy import Column, String, ForeignKey, DateTime, func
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
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
