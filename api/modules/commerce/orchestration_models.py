"""Frozen release requests, provider evidence and non-financial review audit."""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.v1.database.db import Base


class ReleaseIntent(Base):
    __tablename__ = "commerce_release_intents"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_checkout_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_ledger_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    reference = Column(String(80), nullable=False, unique=True)
    coverage_version = Column(UUID(as_uuid=True), nullable=False)
    cumulative_quantity = Column(Numeric(24, 6), nullable=False)
    amount_minor = Column(BigInteger, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    state = Column(String(24), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    submitted_at = Column(DateTime(timezone=True))
    operation_id = Column(String(200))
    lease_id = Column(UUID(as_uuid=True))
    lease_until = Column(DateTime(timezone=True))
    recovery_id = Column(UUID(as_uuid=True))
    attempts = Column(Integer, nullable=False, default=0)
    reason = Column(String(60))
    __table_args__ = (
        UniqueConstraint(
            "item_id",
            "coverage_version",
            "cumulative_quantity",
            name="uq_release_intent_snapshot",
        ),
        CheckConstraint(
            "state IN ('prepared','submitting','unknown','pending','waiting_provider','approved','failed','cancelled','needs_review')",
            name="ck_release_intent_state",
        ),
        CheckConstraint(
            "cumulative_quantity>0 AND amount_minor>=0 AND amount_minor<=9007199254740991 AND attempts>=0",
            name="ck_release_intent_bounds",
        ),
        Index(
            "uq_active_release_intent",
            "item_id",
            unique=True,
            postgresql_where=text(
                "state IN ('prepared','submitting','unknown','pending','waiting_provider')"
            ),
        ),
    )


class ReleaseResponse(Base):
    __tablename__ = "commerce_release_responses"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    intent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_release_intents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    event_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    facts = Column(JSONB, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "intent_id",
            "provider",
            "event_id",
            "fingerprint",
            name="uq_release_response_event",
        ),
    )


class FinanceCase(Base):
    __tablename__ = "commerce_finance_cases"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    target_kind = Column(String(16), nullable=False)
    target_id = Column(UUID(as_uuid=True), nullable=False)
    store_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(60), nullable=False)
    reason = Column(String(60), nullable=False)
    state = Column(String(24), nullable=False, default="open")
    financial_hold = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("target_kind", "target_id", name="uq_finance_case_target"),
        CheckConstraint(
            "target_kind IN ('release','payout','settlement') AND state IN ('open','under_review','awaiting_provider','held','resolved') AND revision>=0",
            name="ck_finance_case_state",
        ),
    )


class FinanceCaseEvent(Base):
    __tablename__ = "commerce_finance_case_events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_finance_cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_id = Column(UUID(as_uuid=True), nullable=False)
    staff_actor_id = Column(UUID(as_uuid=True), ForeignKey("admin_users.id"))
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    action = Column(String(32), nullable=False)
    reason_code = Column(String(60))
    fingerprint = Column(String(64), nullable=False)
    evidence_id = Column(UUID(as_uuid=True))
    evidence_kind = Column(String(24))
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("case_id", "client_id", name="uq_finance_case_command"),
    )


class PayoutStatementAudit(Base):
    __tablename__ = "commerce_payout_statement_audits"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    provider = Column(String(60), nullable=False)
    statement_id = Column(String(200), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    report = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("provider", "statement_id", name="uq_payout_statement_id"),
    )


class ReleaseReconciliation(Base):
    """Immutable link from a fresh provider read to the actual booked cash release."""

    __tablename__ = "commerce_release_reconciliations"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_finance_cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    case_revision = Column(Integer, nullable=False)
    response_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_release_responses.id", ondelete="CASCADE"),
        nullable=False,
    )
    release_id = Column(
        UUID(as_uuid=True),
        ForeignKey("commerce_item_releases.id", ondelete="CASCADE"),
        nullable=False,
    )
    outcome = Column(String(24), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "case_id", "case_revision", name="uq_release_reconciliation_revision"
        ),
        CheckConstraint(
            "case_revision>=0 AND outcome IN ('booked','already_booked')",
            name="ck_release_reconciliation",
        ),
    )
