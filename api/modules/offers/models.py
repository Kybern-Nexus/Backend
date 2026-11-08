"""Immutable scoped offers and explicitly confirmed merchandise agreements."""

from uuid import uuid4
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    String,
    BigInteger,
    DateTime,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class Offer(Base):
    __tablename__ = "negotiation_offers"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    negotiation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_negotiation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    issuer_id = Column(
        UUID(as_uuid=True), ForeignKey("conversation_participants.id"), nullable=False
    )
    issuer_kind = Column(String(16), nullable=False)
    decision_id = Column(
        UUID(as_uuid=True), ForeignKey("pricepal_decisions.id", ondelete="CASCADE")
    )
    review_id = Column(
        UUID(as_uuid=True), ForeignKey("store_seller_reviews.id", ondelete="CASCADE")
    )
    request = Column(JSONB, nullable=False)
    total_minor = Column(BigInteger, nullable=False)
    terms = Column(JSONB, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    issued_epoch = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("negotiation_id", "client_id", name="uq_offer_command"),
    )


class Agreement(Base):
    __tablename__ = "negotiation_agreements"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    offer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("negotiation_offers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    negotiation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_negotiation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    buyer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    total_minor = Column(BigInteger, nullable=False)
    terms = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
