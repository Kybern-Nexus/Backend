"""Durable two-read capture verification; no financial application authority."""
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukCaptureCheckpoint(Base):
    __tablename__='payluk_capture_checkpoints'
    attempt_id=Column(UUID(as_uuid=True),ForeignKey('payluk_order_bindings.attempt_id',ondelete='RESTRICT'),primary_key=True)
    context_digest=Column(String(64),nullable=False)
    credential_scope=Column(String(64),nullable=False)
    generation=Column(UUID(as_uuid=True),nullable=False)
    state=Column(String(16),nullable=False)
    phase=Column(String(16),nullable=False)
    attempts=Column(Integer,nullable=False)
    claim_id=Column(UUID(as_uuid=True))
    lease_until=Column(DateTime(timezone=True))
    next_at=Column(DateTime(timezone=True),nullable=False)
    recovery_id=Column(UUID(as_uuid=True),ForeignKey('persisted_deadlines.id',ondelete='RESTRICT'))
    delivery_event_id=Column(UUID(as_uuid=True),ForeignKey('outbox_events.id',ondelete='RESTRICT'))
    source_charge_id=Column(String(24))
    verified_at=Column(DateTime(timezone=True))
    encrypted_evidence=Column(Text)
    evidence_digest=Column(String(64))
    reason=Column(String(40))
    created_at=Column(DateTime(timezone=True),nullable=False)
    updated_at=Column(DateTime(timezone=True),nullable=False)
    __table_args__=(
        CheckConstraint("state IN ('pending','reading','verified','review') AND phase IN ('escrow','payment') AND attempts>=0",name='ck_payluk_capture_state'),
        CheckConstraint("state!='reading' OR (claim_id IS NOT NULL AND lease_until IS NOT NULL)",name='ck_payluk_capture_lease'),
        CheckConstraint("state!='verified' OR (encrypted_evidence IS NOT NULL AND evidence_digest IS NOT NULL AND verified_at IS NOT NULL)",name='ck_payluk_capture_evidence'),
        Index('ix_payluk_capture_due','state','next_at'))


class PaylukCaptureRead(Base):
    __tablename__='payluk_capture_reads'
    id=Column(UUID(as_uuid=True),primary_key=True,default=uuid4)
    attempt_id=Column(UUID(as_uuid=True),ForeignKey('payluk_capture_checkpoints.attempt_id',ondelete='RESTRICT'),nullable=False,index=True)
    generation=Column(UUID(as_uuid=True),nullable=False)
    phase=Column(String(16),nullable=False)
    encrypted_record=Column(Text,nullable=False)
    record_digest=Column(String(64),nullable=False)
    fetched_at=Column(DateTime(timezone=True),nullable=False)
    __table_args__=(UniqueConstraint('attempt_id','generation','phase',name='uq_payluk_capture_read'),
        CheckConstraint("phase IN ('escrow','payment')",name='ck_payluk_capture_read_phase'))


class PaylukCaptureApplication(Base):
    """One retained application decision per immutable bound attempt."""
    __tablename__ = 'payluk_capture_applications'
    attempt_id = Column(UUID(as_uuid=True), ForeignKey('payluk_capture_checkpoints.attempt_id', ondelete='RESTRICT'), primary_key=True)
    generation = Column(UUID(as_uuid=True), nullable=False)
    evidence_digest = Column(String(64), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    reason = Column(String(40))
    event_id = Column(UUID(as_uuid=True), ForeignKey('outbox_events.id', ondelete='RESTRICT'), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint("state IN ('queued','applied','recovery','review')", name='ck_payluk_application_state'),)
