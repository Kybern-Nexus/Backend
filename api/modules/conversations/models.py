from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    Integer,
    Text,
    DateTime,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    BigInteger,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class ConversationParticipant(Base):
    __tablename__ = "conversation_participants"
    id = Column(UUID(as_uuid=True), primary_key=True)
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    guest_id = Column(
        UUID(as_uuid=True),
        ForeignKey("anonymous_sessions.id", ondelete="CASCADE"),
        unique=True,
    )


class ConversationClaim(Base):
    __tablename__ = "conversation_guest_claims"
    participant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversation_participants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    claimed_at = Column(DateTime(timezone=True), nullable=False)


class Conversation(Base):
    __tablename__ = "store_conversations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True
    )
    buyer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversation_participants.id"),
        nullable=False,
        index=True,
    )
    message_version = Column(BigInteger, nullable=False, default=0, server_default="0")
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    __table_args__ = (
        UniqueConstraint("store_id", "buyer_id", name="uq_store_buyer_conversation"),
    )


class PolicyVersion(Base):
    __tablename__ = "store_selling_policies"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    store_id = Column(
        UUID(as_uuid=True), ForeignKey("stores.id"), nullable=False, index=True
    )
    product_id = Column(
        UUID(as_uuid=True), ForeignKey("catalog_products.id", ondelete="CASCADE")
    )
    version = Column(Integer, nullable=False)
    rules = Column(JSONB, nullable=False)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class NegotiationSession(Base):
    __tablename__ = "store_negotiation_sessions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True), ForeignKey("catalog_products.id"), nullable=False
    )
    variant_id = Column(
        UUID(as_uuid=True), ForeignKey("catalog_variants.id"), nullable=False
    )
    unit_id = Column(UUID(as_uuid=True), ForeignKey("catalog_units.id"), nullable=False)
    quantity = Column(Numeric(24, 6), nullable=False)
    state = Column(String(16), nullable=False, default="open")
    controller = Column(String(16), nullable=False, default="pricepal")
    epoch = Column(Integer, nullable=False, default=1)
    control_token = Column(UUID(as_uuid=True), nullable=False, default=uuid4)
    last_seller_activity = Column(DateTime(timezone=True))
    deadline_id = Column(UUID(as_uuid=True))
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ConversationMessage(Base):
    __tablename__ = "store_conversation_messages"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    negotiation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_negotiation_sessions.id", ondelete="CASCADE"),
    )
    author_id = Column(
        UUID(as_uuid=True), ForeignKey("conversation_participants.id"), nullable=False
    )
    author_kind = Column(String(16), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    ciphertext = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "author_id",
            "client_id",
            name="uq_conversation_message_command",
        ),
    )


class ContextFact(Base):
    __tablename__ = "store_context_facts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversation_messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind = Column(String(32), nullable=False)
    ciphertext = Column(Text, nullable=False)
    confirmed_by = Column(
        UUID(as_uuid=True), ForeignKey("conversation_participants.id")
    )
    confirmed_at = Column(DateTime(timezone=True))
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SellerReview(Base):
    __tablename__ = "store_seller_reviews"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    negotiation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_negotiation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(
        UUID(as_uuid=True), ForeignKey("conversation_participants.id"), nullable=False
    )
    state = Column(String(16), nullable=False, default="pending")
    consented_at = Column(DateTime(timezone=True), nullable=False)
    decided_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    approved_total_minor = Column(BigInteger)
    conditions = Column(String(1000))
    expires_at = Column(DateTime(timezone=True))
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ConversationRead(Base):
    __tablename__ = "store_conversation_reads"
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("store_conversations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    last_read_version = Column(BigInteger, nullable=False, default=0, server_default="0")
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
