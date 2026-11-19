"""Submission and canonical binding provenance for a staging escrow create."""
from sqlalchemy import (
    BigInteger,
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


class PaylukEscrowDispatch(Base):
    __tablename__='payluk_escrow_dispatches'
    attempt_id=Column(UUID(as_uuid=True),ForeignKey('commerce_payment_attempts.id',ondelete='RESTRICT'),primary_key=True)
    merchant_id=Column(BigInteger,nullable=False)
    environment=Column(String(8),nullable=False)
    credential_scope=Column(String(64),nullable=False)
    command_digest=Column(String(64),nullable=False)
    claim_id=Column(UUID(as_uuid=True),nullable=False)
    state=Column(String(16),nullable=False)
    max_delivery_days=Column(Integer,nullable=False)
    encrypted_response=Column(Text)
    read_claim=Column(UUID(as_uuid=True))
    read_until=Column(DateTime(timezone=True))
    read_attempts=Column(Integer,nullable=False)
    submitted_at=Column(DateTime(timezone=True),nullable=False)
    updated_at=Column(DateTime(timezone=True),nullable=False)
    __table_args__=(
        CheckConstraint("environment IN ('test','live') AND merchant_id>0",name='ck_payluk_escrow_scope'),
        CheckConstraint("state IN ('submitting','received','verifying','bound','unknown','review')",name='ck_payluk_escrow_dispatch_state'),
        CheckConstraint('max_delivery_days>=1 AND max_delivery_days<=365 AND read_attempts>=0',name='ck_payluk_escrow_dispatch_limits'),
        CheckConstraint("state NOT IN ('received','verifying','bound') OR encrypted_response IS NOT NULL",name='ck_payluk_escrow_response'),
        Index('ix_payluk_escrow_recovery','merchant_id','state','updated_at'))
