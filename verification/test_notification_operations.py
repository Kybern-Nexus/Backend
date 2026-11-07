"""Operator recovery is dry-run by default, versioned, audited and non-financial."""

# ruff: noqa: F401,F811
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.infrastructure.jobs.service import enqueue
from api.modules.notifications import operations as ops
from api.modules.notifications.models import EmailDelivery, PushDelivery, RecoveryAudit
from verification.test_local_database import local

pytestmark = pytest.mark.integration


def seed(local, channel="email", state="failed"):
    with local.factory.begin() as db:
        source = enqueue(db, "system.health", {"user_id": local.buyer})
        db.flush()
        row = ops.MODELS[channel](
            id=uuid4(),
            event_id=source.id,
            user_id=local.buyer,
            state=state,
            attempts=4,
            available_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(row)
        db.flush()
        return row.id, row.updated_at


def command(at, **extra):
    return dict(
        action="retry_failed",
        expected_updated_at=at,
        operator_ref="ops/synthetic",
        reason_code="configuration_fixed",
        command_id=uuid4(),
        **extra,
    )


@pytest.mark.parametrize("channel", ["email", "push"])
def test_recovery_preview_does_not_write_and_apply_is_idempotent(local, channel):
    ident, at = seed(local, channel)
    body = command(at)
    with local.factory.begin() as db:
        before = db.scalar(select(func.count()).select_from(OutboxEvent))
        assert ops.recover(db, channel, ident, **body)["dry_run"]
        assert db.get(ops.MODELS[channel], ident).state == "failed"
        assert not db.get(RecoveryAudit, body["command_id"])
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == before
        result = ops.recover(db, channel, ident, **body, apply=True)
        assert result["decision"] == "queued" and not result["replayed"]
        row = db.get(ops.MODELS[channel], ident)
        assert row.state == "queued" and row.attempts == 0
        audit = db.get(RecoveryAudit, body["command_id"])
        assert audit.previous_attempts == 4 and audit.previous_state == "failed"
        assert ops.recover(db, channel, ident, **body, apply=True)["replayed"]
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == before + 1


def test_uncertain_delivery_cannot_be_retried_and_suppression_never_sends(local):
    ident, at = seed(local, state="uncertain")
    with local.factory.begin() as db:
        before = db.scalar(select(func.count()).select_from(OutboxEvent))
        with pytest.raises(HTTPException) as error:
            ops.recover(db, "email", ident, **command(at), apply=True)
        assert error.value.status_code == 409
        body = command(at)
        body.update(action="suppress_uncertain", reason_code="reviewed_no_resend")
        assert (
            ops.recover(db, "email", ident, **body, apply=True)["decision"]
            == "suppressed"
        )
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == before


@pytest.mark.parametrize("state", ["accepted", "suppressed", "running", "queued"])
def test_nonfailed_delivery_is_not_requeued(local, state):
    ident, at = seed(local, state=state)
    with local.factory.begin() as db:
        with pytest.raises(HTTPException) as error:
            ops.recover(db, "email", ident, **command(at), apply=True)
        assert error.value.status_code == 409
        assert db.get(EmailDelivery, ident).state == state


def test_stale_version_and_reused_command_conflict_without_extra_work(local):
    ident, at = seed(local)
    with local.factory.begin() as db:
        with pytest.raises(HTTPException) as error:
            ops.recover(
                db, "email", ident, **command(at - timedelta(seconds=1)), apply=True
            )
        assert error.value.status_code == 409
        body = command(at)
        ops.recover(db, "email", ident, **body, apply=True)
        before = db.scalar(select(func.count()).select_from(OutboxEvent))
        body["reason_code"] = "provider_recovered"
        with pytest.raises(HTTPException) as error:
            ops.recover(db, "email", ident, **body, apply=True)
        assert error.value.status_code == 409
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == before


@pytest.mark.parametrize("kind", ["update", "delete"])
def test_recovery_audit_is_immutable(local, kind):
    ident, at = seed(local)
    body = command(at)
    with local.factory.begin() as db:
        ops.recover(db, "email", ident, **body, apply=True)
    with pytest.raises(DBAPIError), local.factory.begin() as db:
        if kind == "update":
            db.execute(
                update(RecoveryAudit)
                .where(RecoveryAudit.command_id == body["command_id"])
                .values(operator_ref="forged")
            )
        else:
            db.execute(
                delete(RecoveryAudit).where(
                    RecoveryAudit.command_id == body["command_id"]
                )
            )
    with local.factory() as db:
        assert db.get(RecoveryAudit, body["command_id"]).operator_ref == "ops/synthetic"


def test_summary_and_listing_never_expose_recipient_content_or_endpoint(local):
    ident, _ = seed(local)
    with local.factory() as db:
        values = ops.listing(db, "email")
        found = next(x for x in values if x["delivery_id"] == str(ident))
        assert set(found) == {
            "delivery_id",
            "channel",
            "state",
            "attempts",
            "updated_at",
        }
        assert ops.summary(db)["email"]["states"]["failed"] >= 1
        with pytest.raises(ValueError):
            ops.listing(db, "email", limit=1000)
