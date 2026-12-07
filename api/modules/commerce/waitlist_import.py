"""Private waitlist snapshots and explicitly requested activation reconciliation."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User

from .benefit_models import BenefitLink, MerchantActivation, WaitlistEntry
from .benefits import email_digest


def volume_records(rows):
    """Both original buyer and seller signups qualify; roles are not identity proof."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError("Provide 1–10000 waitlist records")
    result, seen = [], set()
    for index, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or row.get("role") not in {"buyer", "seller"}:
                raise ValueError()
            ident = UUID(row["id"])
            joined = datetime.fromisoformat(row["createdAt"])
            if (
                joined.tzinfo is None
                or joined > utcnow()
                or not isinstance(row["email"], str)
            ):
                raise ValueError()
            key = email_digest(row["email"])
            if key in seen:
                raise ValueError()
            seen.add(key)
            result.append(
                {
                    "email": row["email"],
                    "joined_at": joined.isoformat(),
                    "source_ref": "martsplaza-waitlist:" + str(ident),
                }
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ValueError(f"Waitlist row {index} needs provenance review") from None
    return result


def reconcile_known_activation(db, email, *, now=None):
    """Link a late trusted import without changing the original activation clock.

    Unknown historical activation is not guessed; unverified/unmatched accounts
    remain unclaimed and can qualify normally on future activation.
    """
    now = now or utcnow()
    user = db.scalar(
        select(User)
        .where(func.lower(func.trim(User.email)) == email.strip().lower())
        .with_for_update(read=True)
    )
    if (
        not user
        or user.deleted_at
        or not user.is_active
        or not user.email_verified
        or user.role != RoleType.MERCHANT
    ):
        return "awaiting_verified_merchant"
    activation = db.get(MerchantActivation, user.id, with_for_update=True)
    if not activation:
        return "awaiting_activation"
    if activation.historical_unknown or not activation.activated_at:
        return "activation_history_requires_review"
    digest = email_digest(user.email)
    entry = db.get(WaitlistEntry, digest, with_for_update=True)
    if (
        not entry
        or entry.joined_at > activation.activated_at
        or entry.claimed_by not in {None, user.id}
    ):
        return "eligibility_requires_review"
    if activation.waitlist_digest:
        return (
            "already_linked"
            if activation.waitlist_digest == digest
            else "eligibility_requires_review"
        )
    entry.claimed_by = user.id
    activation.waitlist_digest = digest
    db.add(
        BenefitLink(
            merchant_id=user.id,
            email_digest=digest,
            activated_at=activation.activated_at,
            source_ref=entry.source_ref,
            linked_at=now,
        )
    )
    db.flush()
    return "linked_original_activation"
