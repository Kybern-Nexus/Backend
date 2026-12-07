"""Private launch-benefit provenance; no merchant-controlled eligibility flag."""

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class WaitlistEntry(Base):
    __tablename__ = "commerce_waitlist_entries"
    email_digest = Column(String(64), primary_key=True)
    joined_at = Column(DateTime(timezone=True), nullable=False)
    source_ref = Column(String(250), nullable=False)
    # Deliberately retained without a user FK: account deletion must not make
    # an already consumed email benefit claimable by a replacement account.
    claimed_by = Column(UUID(as_uuid=True), nullable=True, unique=True)


class MerchantActivation(Base):
    __tablename__ = "commerce_merchant_activations"
    merchant_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    store_id = Column(UUID(as_uuid=True), nullable=True)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    historical_unknown = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    waitlist_digest = Column(
        String(64), ForeignKey("commerce_waitlist_entries.email_digest"), nullable=True
    )
    __table_args__ = (
        CheckConstraint(
            "(historical_unknown AND activated_at IS NULL) OR (NOT historical_unknown AND activated_at IS NOT NULL)",
            name="ck_merchant_activation_known",
        ),
    )


class BenefitLink(Base):
    """Operator reconciliation provenance; the eligibility clock is never reset."""

    __tablename__ = "commerce_benefit_links"
    merchant_id = Column(UUID(as_uuid=True), primary_key=True)
    email_digest = Column(
        String(64), ForeignKey("commerce_waitlist_entries.email_digest"), nullable=False
    )
    activated_at = Column(DateTime(timezone=True), nullable=False)
    source_ref = Column(String(250), nullable=False)
    linked_at = Column(DateTime(timezone=True), nullable=False)
