"""Canonical commission owed back to an eligible merchant; never available cash."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class CommissionRebate(Base):
    __tablename__ = "commerce_commission_rebates"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    observation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payluk_commission_observations.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    attempt_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_payment_attempts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    merchant_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    merchant_id = Column(BigInteger, nullable=False)
    provider_id = Column(String(24), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    state = Column(String(16), nullable=False, default="pending")
    reason = Column(String(64))
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "credential_scope",
            "merchant_id",
            "provider_id",
            name="uq_commission_rebate_origin",
        ),
        CheckConstraint(
            "amount_minor>0 AND merchant_id>0 AND ((state='pending' AND reason IS NULL) OR (state='review' AND reason IS NOT NULL))",
            name="ck_commission_rebate_state",
        ),
    )
