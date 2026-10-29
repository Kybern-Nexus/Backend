"""Immutable physical packing scope; original paid fulfilment items remain intact."""

from sqlalchemy import Column, ForeignKey, String, Integer, DateTime, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class PackingScope(Base):
    __tablename__ = "commerce_packing_scopes"
    id = Column(UUID(as_uuid=True), primary_key=True)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    scope_version = Column(UUID(as_uuid=True), nullable=False)
    quantities = Column(JSONB, nullable=False)
    sequence = Column(Integer, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("order_id", "client_id", name="uq_packing_scope_command"),
        UniqueConstraint("order_id", "sequence", name="uq_packing_scope_sequence"),
    )
