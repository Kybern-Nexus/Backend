from sqlalchemy import Column, ForeignKey, Integer, String, DateTime, Index, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class DiscoveryPreferences(Base):
    __tablename__ = "discovery_preferences"
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    config = Column(JSONB, nullable=False, default=dict, server_default="{}")


class DiscoverySignal(Base):
    __tablename__ = "discovery_signals"
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    kind = Column(String(8), primary_key=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (Index("ix_discovery_signal_user_time", "user_id", "updated_at"),)
