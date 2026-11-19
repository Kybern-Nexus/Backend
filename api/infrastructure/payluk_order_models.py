"""Immutable provenance for a staging payment attempt; no funding authority."""
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukOrderBinding(Base):
    __tablename__ = "payluk_order_bindings"
    attempt_id = Column(UUID(as_uuid=True), ForeignKey("commerce_payment_attempts.id", ondelete="RESTRICT"), primary_key=True)
    merchant_id = Column(BigInteger, nullable=False)
    environment = Column(String(8), nullable=False)
    escrow_id = Column(String(24), nullable=False)
    buyer_binding_id = Column(UUID(as_uuid=True), ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"), nullable=False)
    seller_binding_id = Column(UUID(as_uuid=True), ForeignKey("payluk_customer_bindings.id", ondelete="RESTRICT"), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    context_digest = Column(String(64), nullable=False)
    encrypted_context = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("environment", "merchant_id", "escrow_id", name="uq_payluk_order_escrow"),
        CheckConstraint("environment IN ('test','live') AND merchant_id>0", name="ck_payluk_order_scope"),
        CheckConstraint("buyer_binding_id!=seller_binding_id", name="ck_payluk_order_parties"),
    )
