"""Latest canonical escrow monitoring evidence; never a refund receipt."""
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukSettlementPoll(Base):
    __tablename__ = 'payluk_settlement_polls'
    attempt_id = Column(UUID(as_uuid=True), ForeignKey('payluk_order_bindings.attempt_id', ondelete='RESTRICT'), primary_key=True)
    credential_scope = Column(String(64), nullable=False)
    context_digest = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    attempts = Column(Integer, nullable=False)
    phase = Column(String(16), nullable=False, default='escrow', server_default='escrow')
    record_phase = Column(String(16), nullable=False, default='escrow', server_default='escrow')
    escrow_record = Column(Text)
    escrow_digest = Column(String(64))
    escrow_observed_at = Column(DateTime(timezone=True))
    next_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    claim_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    event_id = Column(UUID(as_uuid=True), ForeignKey('outbox_events.id', ondelete='RESTRICT'))
    reason = Column(String(40))
    encrypted_record = Column(Text)
    record_digest = Column(String(64))
    observed_at = Column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("state IN ('ready','reading','review') AND attempts>=0 AND phase IN ('escrow','payment') AND record_phase IN ('escrow','payment')", name='ck_payluk_settlement_poll_state'),
        Index('ix_payluk_settlement_poll_due', 'state', 'next_at'))
