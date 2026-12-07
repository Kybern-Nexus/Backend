"""Server-provisioned staff grants; MFA elevation is bound to a browser session."""

from uuid import uuid4
from sqlalchemy import Column, String, Integer, BigInteger, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from api.v1.database.db import Base


class StaffGrant(Base):
    __tablename__ = "support_staff_grants"
    user_id = Column(
        UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True
    )
    state = Column(String(16), nullable=False)
    permissions = Column(JSONB, nullable=False)
    version = Column(Integer, nullable=False)
    secret_ciphertext = Column(Text)
    pending_ciphertext = Column(Text)
    pending_until = Column(DateTime(timezone=True))
    last_counter = Column(BigInteger, nullable=False, default=-1)
    failures = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False)


class StaffElevation(Base):
    __tablename__ = "support_staff_elevations"
    session_id = Column(
        UUID(as_uuid=True),
        ForeignKey("admin_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("support_staff_grants.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grant_version = Column(Integer, nullable=False)
    verified_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class StaffAssignment(Base):
    __tablename__ = "support_case_assignments"
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("support_staff_grants.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    assigned_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))


class StaffAudit(Base):
    __tablename__ = "support_staff_audit"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("support_staff_grants.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event = Column(String(32), nullable=False)
    operator_ref = Column(String(160), nullable=False)
    facts = Column(JSONB, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)


class StaffWork(Base):
    __tablename__ = "support_work_items"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    reference = Column(String(32), nullable=False, unique=True)
    review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("purchase_reviews.id", ondelete="CASCADE"),
        unique=True,
    )
    finance_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_finance_cases.id", ondelete="CASCADE"),
        unique=True,
    )
    assigned_id = Column(
        UUID(as_uuid=True),
        ForeignKey("support_staff_grants.user_id", ondelete="SET NULL"),
    )
    revision = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False)


class StaffCommand(Base):
    __tablename__ = "support_case_commands"
    client_id = Column(UUID(as_uuid=True), primary_key=True)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id = Column(UUID(as_uuid=True), ForeignKey("admin_users.id"), nullable=False)
    kind = Column(String(16), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    core_version = Column(UUID(as_uuid=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
