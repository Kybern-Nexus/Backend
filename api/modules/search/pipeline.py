"""Lease/retry external projections outside business transactions, with version fencing."""

from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select, text, or_, update
from sqlalchemy.orm import Session
from api.infrastructure.jobs.models import utcnow
from api.v1.utils.config import settings
from .models import SearchState, SearchGeneration
from .projection import snapshot

LOCK_ID = 739154291


@contextmanager
def coordinator(factory, lock_id=LOCK_ID):
    # Session advisory lock coordinates indexers/cutovers only, never catalog writers.
    connection = factory.kw["bind"].connect()
    db = Session(bind=connection)
    try:
        db.execute(text("SET lock_timeout = '10s'"))
        db.execute(text("SELECT pg_advisory_lock(:key)"), {"key": lock_id})
        db.commit()
        yield db
    finally:
        try:
            db.rollback()
            db.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_id})
            db.execute(text("RESET lock_timeout"))
            db.commit()
        finally:
            db.close()
            connection.close()


def alias():
    return settings.SEARCH_INDEX + "-read"


def ensure(factory, adapter):
    with coordinator(factory) as db:
        active = db.execute(
            select(SearchGeneration).where(
                SearchGeneration.state == "active",
                SearchGeneration.name.startswith(
                    settings.SEARCH_INDEX + "-g", autoescape=True
                ),
            )
        ).scalar_one_or_none()
        name = active.name if active else settings.SEARCH_INDEX + "-g" + uuid4().hex
        db.commit()
        created = adapter.create(name)
        if not active:
            active = SearchGeneration(name=name, state="active")
            db.add(active)
        if created:
            db.execute(
                update(SearchState).values(
                    indexed_revision=0, requested_revision=SearchState.revision
                )
            )
        db.commit()
        adapter.cutover(alias(), name)
        return active.name


def claim(factory):
    now = utcnow()
    with factory.begin() as db:
        row = db.execute(
            select(SearchState)
            .where(
                SearchState.indexed_revision < SearchState.requested_revision,
                SearchState.next_attempt_at <= now,
                or_(SearchState.lease_until.is_(None), SearchState.lease_until < now),
            )
            .order_by(SearchState.changed_at, SearchState.product_id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if not row:
            return None
        lease = uuid4()
        row.lease_id = lease
        row.lease_until = now + timedelta(seconds=settings.SEARCH_LEASE_SECONDS)
        return row.product_id, lease


def deliver(factory, adapter, ident):
    source = snapshot(factory, ident)
    if not source:
        return None
    revision, document = source
    with coordinator(factory) as db:
        names = list(
            db.scalars(
                select(SearchGeneration.name).where(
                    SearchGeneration.state.in_(["active", "building"]),
                    SearchGeneration.name.startswith(
                        settings.SEARCH_INDEX + "-g", autoescape=True
                    ),
                )
            )
        )
        if not names:
            raise RuntimeError("Search generation is not initialized")
        # No transaction, stock lock or catalog write is held during the external calls.
        db.commit()
        for name in names:
            adapter.upsert(name, str(ident), document, revision)
    return revision


def step(factory, adapter):
    lease = claim(factory)
    if not lease:
        return False
    ident, token = lease
    revision = None
    try:
        revision = deliver(factory, adapter, ident)
    finally:
        with factory.begin() as db:
            row = db.execute(
                select(SearchState)
                .where(SearchState.product_id == ident)
                .with_for_update()
            ).scalar_one_or_none()
            if row and row.lease_id == token:
                row.lease_id = None
                row.lease_until = None
                if revision is not None:
                    row.indexed_revision = max(row.indexed_revision, revision)
                    row.attempts = 0
                    row.last_error = None
                    row.next_attempt_at = utcnow()
                else:
                    row.attempts += 1
                    row.last_error = "ProjectionUnavailable"
                    row.next_attempt_at = utcnow() + timedelta(
                        seconds=min(300, 2 ** min(row.attempts, 8))
                    )
    return True


def identifiers(factory, batch=100):
    cursor = None
    while True:
        with factory() as db:
            query = (
                select(SearchState.product_id)
                .order_by(SearchState.product_id)
                .limit(batch)
            )
            if cursor:
                query = query.where(SearchState.product_id > cursor)
            rows = list(db.scalars(query))
        if not rows:
            return
        yield from rows
        cursor = rows[-1]


def rebuild(factory, adapter, *, before_cutover=None):
    # Serialize full rebuilds on a separate pinned session lock. A dead builder
    # releases this lock; its unfinished generation can then be retired safely.
    with coordinator(factory, LOCK_ID + 1):
        return _rebuild(factory, adapter, before_cutover=before_cutover)


def _rebuild(factory, adapter, *, before_cutover=None):
    name = settings.SEARCH_INDEX + "-g" + uuid4().hex
    adapter.create(name)
    with coordinator(factory) as db:
        db.execute(
            update(SearchGeneration)
            .where(
                SearchGeneration.state == "building",
                SearchGeneration.name.startswith(
                    settings.SEARCH_INDEX + "-g", autoescape=True
                ),
            )
            .values(state="retired")
        )
        db.add(SearchGeneration(name=name, state="building"))
        db.commit()
    # Online indexers dual-write to this registered generation. Older backfill
    # snapshots cannot overwrite newer writes (external_gte revision fencing).
    for ident in identifiers(factory):
        source = snapshot(factory, ident)
        if source:
            adapter.upsert(name, str(ident), source[1], source[0])
    if before_cutover:
        before_cutover()
    adapter.refresh(name)
    with coordinator(factory) as db:
        adapter.cutover(alias(), name)
        for row in db.scalars(
            select(SearchGeneration).where(
                SearchGeneration.state == "active",
                SearchGeneration.name.startswith(
                    settings.SEARCH_INDEX + "-g", autoescape=True
                ),
            )
        ):
            row.state = "retired"
        db.get(SearchGeneration, name).state = "active"
        db.commit()
    return name


def reconcile(factory, adapter):
    # A fresh generation also repairs out-of-band deletion/version corruption.
    # Reusing a damaged index could reject an authoritative lower external version.
    return rebuild(factory, adapter)
