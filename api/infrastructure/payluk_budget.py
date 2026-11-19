"""Shared account request lease, compatible with the canonical verification worker."""
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import uuid4

from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_execution_models import PaylukAPIBudget
from api.infrastructure.payluk_persistence import staging_config


@dataclass(frozen=True)
class RequestLease:
    merchant_id: int = field(repr=False)
    token: object = field(repr=False)


def reserve(db,config,*,now=None):
    """Reserve in caller's transaction; commit before I/O. No sleeping/retries."""
    staging_config(config,'PAYLUK_STAGING_RECONCILIATION_ENABLED')
    now=now or utcnow()
    db.execute(insert(PaylukAPIBudget).values(merchant_id=config.PAYLUK_MERCHANT_ID,next_at=now).on_conflict_do_nothing())
    row=db.get(PaylukAPIBudget,config.PAYLUK_MERCHANT_ID,with_for_update=True,populate_existing=True)
    due=max(row.next_at,row.lease_until or now)
    if due>now:return None,due
    token=uuid4()
    row.next_at=now+timedelta(seconds=config.PAYLUK_API_MIN_INTERVAL_SECONDS)
    row.lease_id,row.lease_until=token,now+timedelta(seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS)
    return RequestLease(config.PAYLUK_MERCHANT_ID,token),None


def release(factory,config,lease,*,retry_after=0,now=None):
    """Stale callers cannot clear newer leases; provider cooldown is account-wide."""
    if not isinstance(lease,RequestLease) or lease.merchant_id!=config.PAYLUK_MERCHANT_ID:
        raise ValueError('Invalid Payluk request lease')
    now=now or utcnow()
    with factory.begin() as db:
        row=db.get(PaylukAPIBudget,lease.merchant_id,with_for_update=True)
        if not row:return False
        if type(retry_after) is int and retry_after>0:
            row.next_at=max(row.next_at,now+timedelta(seconds=min(retry_after,3600)))
        if row.lease_id!=lease.token:return False
        row.lease_id=row.lease_until=None
        return True
