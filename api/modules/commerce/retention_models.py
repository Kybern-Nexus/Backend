"""Immutable commercial proposals and explicit paid-order retention acceptance."""

from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class RetentionProposal(Base):
    __tablename__ = "commerce_retention_proposals"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_cancellation_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seller_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    terms = Column(JSONB, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "request_id", "seller_id", "client_id", name="uq_retention_proposal_command"
        ),
    )


class RetentionAcceptance(Base):
    __tablename__ = "commerce_retention_acceptances"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_cancellation_requests.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    proposal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_retention_proposals.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=False)
    terms = Column(JSONB, nullable=False)
