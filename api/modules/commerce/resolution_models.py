"""Immutable mutual case outcomes, never evidence of executed financial settlement."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    ForeignKey,
    String,
    DateTime,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from api.v1.database.db import Base


class ResolutionProposal(Base):
    __tablename__ = "commerce_dispute_resolution_proposals"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entry_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_entries.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    outcome = Column(String(32), nullable=False)
    policy_version = Column(String(40), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_resolution_proposal_command"),
        CheckConstraint(
            "outcome IN ('refund_without_return','return_for_refund','keep_without_refund') AND policy_version='dispute-resolution-v1'",
            name="ck_resolution_outcome",
        ),
    )


class ResolutionAcceptance(Base):
    __tablename__ = "commerce_dispute_resolution_acceptances"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    proposal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_resolution_proposals.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    entry_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_dispute_entries.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_resolution_accept_command"),
    )
