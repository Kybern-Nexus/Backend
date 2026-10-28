"""Read-only matching of verified payout observations in a local recording window.

Not proof of bank/custody settlement, and never an automatic journal repair.
"""

from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed

from .ledger import digest
from .orchestration_models import PayoutStatementAudit
from .payout_models import PayoutReceipt, PayoutRequest
from .payouts import TrustedPayoutObservation
from .service import reject


def key(operation):
    return digest(
        [
            operation["provider"],
            operation["reference"],
            operation["operation_id"],
            operation["outcome"],
        ]
    )


def economic(operation):
    return {
        name: operation.get(name)
        for name in [
            "provider",
            "reference",
            "operation_id",
            "outcome",
            "amount_minor",
            "fee_minor",
            "bank_net_minor",
            "currency",
            "beneficiary_token",
            "returned_minor",
        ]
    }


class TrustedStatement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    statement_id: str = Field(min_length=1, max_length=200)
    window_start: AwareDatetime
    window_end: AwareDatetime
    complete: Annotated[bool, Field(strict=True)]
    operations: list[TrustedPayoutObservation] = Field(max_length=1000)

    @model_validator(mode="after")
    def coverage(self):
        if not self.complete or self.window_start >= self.window_end:
            raise ValueError("Declare complete nonempty recording-window coverage")
        identities = [key(row.model_dump(mode="json")) for row in self.operations]
        if len(set(identities)) != len(identities) or any(
            row.provider != self.provider for row in self.operations
        ):
            raise ValueError(
                "Normalize unique operation/outcome snapshots for this provider"
            )
        return self


@observed("payout.statement")
def reconcile(db, statement: TrustedStatement, *, now=None):
    now = now or utcnow()
    if statement.window_end > now:
        raise ValueError("A future recording window cannot be reconciled")
    payload = statement.model_dump(mode="json")
    payload["operations"].sort(key=key)
    fingerprint = digest(payload)
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "ledger-provider:" + statement.provider},
    )
    old = db.scalar(
        select(PayoutStatementAudit).where(
            PayoutStatementAudit.provider == statement.provider,
            PayoutStatementAudit.statement_id == statement.statement_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("Conflicting payout statement")
        return old
    rows = list(
        db.scalars(
            select(PayoutReceipt)
            .where(
                PayoutReceipt.provider == statement.provider,
                PayoutReceipt.recorded_at >= statement.window_start,
                PayoutReceipt.recorded_at < statement.window_end,
            )
            .order_by(PayoutReceipt.recorded_at, PayoutReceipt.id)
            .limit(1001)
        )
    )
    local = {key(row.facts): economic(row.facts) for row in rows}
    declared = {
        key(row.model_dump(mode="json")): economic(row.model_dump(mode="json"))
        for row in statement.operations
    }
    missing_local = sorted(declared.keys() - local.keys())
    missing_statement = sorted(local.keys() - declared.keys())
    mismatched = sorted(
        k for k in declared.keys() & local.keys() if declared[k] != local[k]
    )
    references = {
        row["reference"] for row in list(local.values()) + list(declared.values())
    }
    unresolved = list(
        db.scalars(
            select(PayoutRequest.reference).where(
                PayoutRequest.provider == statement.provider,
                PayoutRequest.reference.in_(references),
                PayoutRequest.reconciliation_required.is_(True),
            )
        )
    )
    report = {
        "scope": "latest_provider_payout_observations_by_operation_outcome_in_local_recording_window",
        "complete": len(rows) <= 1000,
        "matched": len(declared.keys() & local.keys()) - len(mismatched),
        "missing_local": missing_local,
        "missing_statement": missing_statement,
        "mismatched": mismatched,
        "unresolved_targets": [
            digest([statement.provider, ref]) for ref in sorted(unresolved)
        ],
        "references": [digest([statement.provider, ref]) for ref in sorted(references)],
        "passed": len(rows) <= 1000
        and not (missing_local or missing_statement or mismatched or unresolved),
        "bank_or_custody_settlement_confirmed": False,
        "financial_effects_applied": False,
    }
    row = PayoutStatementAudit(
        provider=statement.provider,
        statement_id=statement.statement_id,
        fingerprint=fingerprint,
        window_start=statement.window_start,
        window_end=statement.window_end,
        report=report,
        created_at=now,
    )
    db.add(row)
    db.flush()
    return row
