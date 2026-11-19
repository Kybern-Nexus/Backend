from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class ShippingOperation(Base):
    __tablename__ = "shipping_sandbox_operations"
    id = Column(UUID(as_uuid=True), primary_key=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    store_id = Column(UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    kind = Column(String(16), nullable=False)
    scope = Column(String(64), nullable=False)
    digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    encrypted_request = Column(Text, nullable=False)
    encrypted_response = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("actor_id", "client_id", name="uq_shipping_sandbox_command"),
        CheckConstraint(
            "kind IN ('address','quote') AND state IN ('submitting','complete','unknown','rejected','review')",
            name="ck_shipping_sandbox_operation",
        ),
        CheckConstraint(
            "expires_at>created_at AND (state!='complete' OR encrypted_response IS NOT NULL)",
            name="ck_shipping_sandbox_evidence",
        ),
    )


class ShippingBudget(Base):
    __tablename__ = "shipping_provider_budgets"
    scope = Column(String(64), primary_key=True)
    next_at = Column(DateTime(timezone=True), nullable=False)
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    categories = Column(JSONB)
    categories_until = Column(DateTime(timezone=True))
