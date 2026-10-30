"""One durable like/save per account and product; no stock or pricing authority."""

from sqlalchemy import (
    Index,
    Column,
    DateTime,
    ForeignKey,
    String,
    CheckConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class ProductEngagement(Base):
    __tablename__ = "product_engagement"
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    kind = Column(String(8), primary_key=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        Index("ix_product_engagement_count", "product_id", "kind"),
        CheckConstraint("kind IN ('like','save')", name="ck_product_engagement_kind"),
    )
