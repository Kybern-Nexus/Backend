from uuid import uuid4
from sqlalchemy import (
    Column,
    Index,
    String,
    Integer,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class DecisionRecord(Base):
    __tablename__ = "pricepal_decisions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    negotiation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_negotiation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    epoch = Column(Integer, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    request = Column(JSONB, nullable=False)
    memory = Column(JSONB, nullable=False)
    public = Column(JSONB, nullable=False)
    audit = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        Index("ix_pricepal_history", "negotiation_id", "created_at", "id"),
        UniqueConstraint("negotiation_id", "client_id", name="uq_pricepal_command"),
    )
