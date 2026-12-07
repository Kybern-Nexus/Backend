"""Immutable operator commands; staff input never establishes financial finality."""

from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce.ledger import digest
from api.modules.support import access
from api.v1.database.db import Base


class AdminCommand(Base):
    __tablename__ = "admin_operator_commands"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("admin_users.id"), nullable=False)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    action = Column(String(40), nullable=False)
    target_id = Column(UUID(as_uuid=True), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    reason = Column(String(300), nullable=False)
    result = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("actor_id", "client_id", name="uq_admin_command"),
    )


def previous(db, actor, body, action, target_id):
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"admin:{actor.id}:{body.client_id}"},
    )
    fp = digest(
        {"action": action, "target": str(target_id), **body.model_dump(mode="json")}
    )
    old = db.scalar(
        select(AdminCommand).where(
            AdminCommand.actor_id == actor.id, AdminCommand.client_id == body.client_id
        )
    )
    if old and old.fingerprint != fp:
        raise HTTPException(409, "Conflicting operator command; refresh and try again")
    return old, fp


def record(db, actor, grant, body, action, target_id, fp, result):
    db.add(
        AdminCommand(
            actor_id=actor.id,
            client_id=body.client_id,
            action=action,
            target_id=target_id,
            fingerprint=fp,
            reason=body.reason,
            result=result,
            created_at=utcnow(),
        )
    )
    access.audit(
        db,
        grant,
        action,
        f"staff:{actor.id}",
        {
            "target_id": str(target_id),
            "client_id": str(body.client_id),
            "reason": body.reason,
            "result": result,
        },
    )
    db.flush()


def expected_revision(body, actual):
    if body.expected_revision is None:
        raise HTTPException(422, "A current recovery revision is required")
    if body.expected_revision != actual:
        raise HTTPException(409, "Recovery state changed; refresh before continuing")


def revision(db, target_id):
    from sqlalchemy import func

    return db.scalar(
        select(func.count(AdminCommand.id)).where(AdminCommand.target_id == target_id)
    )


def payout_lookup_limit(db, payout_id, base):
    from sqlalchemy import func

    extra = db.scalar(
        select(func.count(AdminCommand.id)).where(
            AdminCommand.target_id == payout_id,
            AdminCommand.action == "payout_lookup_resumed",
        )
    )
    return base + extra
