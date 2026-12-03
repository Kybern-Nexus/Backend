"""Durable invocation/budget ledger. Reply prose is encrypted; no private pricing."""

from sqlalchemy import (
    Column,
    String,
    BigInteger,
    Integer,
    Date,
    DateTime,
    Index,
    ForeignKey,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class Invocation(Base):
    __tablename__ = "pricepal_model_invocations"
    message_id = Column(UUID(as_uuid=True), primary_key=True)
    negotiation_id = Column(UUID(as_uuid=True), nullable=False)
    store_id = Column(UUID(as_uuid=True), nullable=False)
    buyer_id = Column(UUID(as_uuid=True), nullable=False)
    day = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    deadline_at = Column(DateTime(timezone=True), nullable=False)
    reserved_microusd = Column(BigInteger, nullable=False)
    provider = Column(String(32), nullable=False)
    model = Column(String(100), nullable=False)
    output_token_limit = Column(Integer, nullable=False)
    fence = Column(String(64), nullable=False)
    input_rate_microusd = Column(BigInteger)
    output_rate_microusd = Column(BigInteger)
    input_tokens = Column(Integer)
    output_tokens = Column(Integer)
    thinking_tokens = Column(Integer)
    state = Column(String(16), nullable=False)
    result = Column(JSONB)
    __table_args__ = (
        Index("ix_model_invocation_day", "day"),
        Index("ix_model_invocation_created", "created_at"),
        Index(
            "ix_model_invocation_retention",
            "created_at",
            postgresql_where=text("state!='reserved' AND result IS NOT NULL"),
        ),
        Index(
            "ix_model_invocation_active",
            "deadline_at",
            postgresql_where=text("state='reserved'"),
        ),
        Index(
            "ix_model_invocation_failure",
            "provider",
            "model",
            "created_at",
            postgresql_where=text("state='unavailable'"),
        ),
        Index("ix_model_invocation_buyer_time", "buyer_id", "created_at"),
        Index("ix_model_invocation_store_time", "store_id", "created_at"),
    )


class Turn(Base):
    __tablename__ = "pricepal_conversation_turns"
    message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversation_messages.id", ondelete="CASCADE"),
        primary_key=True,
    )
    negotiation_id = Column(UUID(as_uuid=True), nullable=False)
    buyer_id = Column(UUID(as_uuid=True), nullable=False)
    queued_epoch = Column(Integer, nullable=False)
    queued_activity = Column(BigInteger, nullable=False)
    state = Column(String(16), nullable=False, default="queued")
    response_message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversation_messages.id", ondelete="SET NULL"),
        unique=True,
    )
    action = Column(JSONB)
    recovery_deadline_id = Column(UUID(as_uuid=True))
    created_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index(
            "ix_model_turn_queued",
            "created_at",
            postgresql_where=text("state='queued'"),
        ),
    )


class RouteRun(Base):
    """One turn coordinator; it is not a billable invocation."""

    __tablename__ = "marts_model_route_runs"
    message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversation_messages.id", ondelete="CASCADE"),
        primary_key=True,
    )
    negotiation_id = Column(UUID(as_uuid=True), nullable=False)
    store_id = Column(UUID(as_uuid=True), nullable=False)
    buyer_id = Column(UUID(as_uuid=True), nullable=False)
    fence = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    deadline_at = Column(DateTime(timezone=True), nullable=False)
    state = Column(String(16), nullable=False)
    result = Column(JSONB)
    __table_args__ = (
        Index(
            "ix_marts_route_retention",
            "created_at",
            postgresql_where=text("state!='reserved' AND result IS NOT NULL"),
        ),
    )
