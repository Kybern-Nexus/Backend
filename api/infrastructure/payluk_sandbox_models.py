"""Durable sandbox escrow quote claim before an application payment exists."""

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukSandboxCheckout(Base):
    __tablename__ = "payluk_sandbox_checkouts"
    order_id = Column(
        UUID(as_uuid=True), ForeignKey("commerce_checkout_orders.id"), primary_key=True
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    context_digest = Column(String(64), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    encrypted_response = Column(Text)
    attempt_id = Column(UUID(as_uuid=True), ForeignKey("commerce_payment_attempts.id"))
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "state IN ('submitting','received','bound','unknown','review')",
            name="ck_payluk_sandbox_state",
        ),
    )
