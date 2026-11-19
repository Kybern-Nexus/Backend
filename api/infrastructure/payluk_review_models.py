"""Immutable maintenance audit, retained independently of operational row cleanup."""
from sqlalchemy import Column, DateTime, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from api.v1.database.db import Base


class PaylukReverificationAudit(Base):
    __tablename__ = 'payluk_reverification_audit'
    command_id = Column(UUID(as_uuid=True), primary_key=True)
    command_digest = Column(String(64), nullable=False)
    attempt_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    operator_ref = Column(String(80), nullable=False)
    reason = Column(String(40), nullable=False)
    credential_scope = Column(String(64), nullable=False)
    context_digest = Column(String(64), nullable=False)
    old_generation = Column(UUID(as_uuid=True), nullable=False)
    new_generation = Column(UUID(as_uuid=True), nullable=False)
    old_state = Column(String(16), nullable=False)
    old_reason = Column(String(40))
    old_verified_at = Column(DateTime(timezone=True))
    old_evidence_digest = Column(String(64))
    old_encrypted_evidence = Column(Text)
    old_delivery_event_id = Column(UUID(as_uuid=True))
    old_application_generation = Column(UUID(as_uuid=True))
    old_application_state = Column(String(16))
    old_application_reason = Column(String(40))
    old_application_event_id = Column(UUID(as_uuid=True))
    old_application_evidence_digest = Column(String(64))
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint('attempt_id', 'new_generation', name='uq_payluk_reverification_generation'),)
