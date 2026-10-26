"""Versioned merchant-owned promotion settings; checkout records freeze usage."""

from sqlalchemy import Column, Integer, ForeignKey, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class PromotionSettings(Base):
    __tablename__ = "store_promotion_settings"
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        primary_key=True,
    )
    revision = Column(Integer, nullable=False, default=0)
    config = Column(JSONB, nullable=False)
    __table_args__ = (CheckConstraint("revision>=0", name="ck_promotion_revision"),)
