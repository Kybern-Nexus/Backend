"""Stable storefront identities and race-safe per-user read cursors."""

# ruff: noqa: F811
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Response
from sqlalchemy import delete

from api.modules.conversations import http
from api.modules.conversations.models import ConversationRead
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.resources.store_resource import public_identity
from api.v1.app.user.models.user_model import User
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture
def storefronts(chat):
    factory = chat[0]
    ids, owners = [], []

    def create(name):
        with factory.begin() as db:
            owner = User(
                id=uuid4(),
                email=f"{uuid4()}@example.test",
                first_name="Synthetic",
                last_name="Merchant",
            )
            db.add(owner)
            db.flush()
            store = Store(
                owner_id=owner.id, store_name=name, address="Akure", location="Akure"
            )
            db.add(store)
            db.flush()
            ids.append(store.id)
            owners.append(owner.id)
            return store.id, store.slug

    yield factory, create
    with factory.begin() as db:
        db.execute(delete(Store).where(Store.id.in_(ids)))
        db.execute(delete(User).where(User.id.in_(owners)))


def test_slug_collision_and_name_changes_keep_correct_storefront(storefronts):
    factory, create = storefronts
    prefix = uuid4().hex[:8]
    first, slug1 = create(prefix + " A&B")
    second, slug2 = create(prefix + " A B")
    assert slug1 != slug2
    with factory.begin() as db:
        assert public_identity(slug1, Response(), db)["id"] == first
        assert public_identity(slug2, Response(), db)["id"] == second
        db.get(Store, first).store_name = prefix + " renamed"
    with factory.begin() as db:
        assert db.get(Store, first).slug == slug1
        assert public_identity(slug1, Response(), db)["id"] == first


def test_natural_suffix_and_uuid_names_do_not_conflict(storefronts):
    _, create = storefronts
    prefix = uuid4().hex[:8]
    _, natural = create(prefix + "-a-b-2")
    _, first = create(prefix + " A&B")
    _, second = create(prefix + " A B")
    assert len({natural, first, second}) == 3
    ident, slug = create(str(uuid4()))
    assert slug.startswith("store-")
    with storefronts[0].begin() as db:
        assert public_identity(slug, Response(), db)["id"] == ident


def test_concurrent_first_reads_succeed_and_use_single_cursor(chat):
    factory, _, buyer, _, cid, _ = chat
    ready = Barrier(2)

    def read():
        with factory() as db:
            user = db.get(User, buyer)
            ready.wait(timeout=5)
            return http.mark_read(cid, user, db)["last_read_version"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: read(), range(2)))
    assert results[0] == results[1]
    with factory.begin() as db:
        assert db.get(ConversationRead, (cid, buyer)).last_read_version == results[0]


def test_stale_read_never_moves_cursor_backwards(chat):
    factory, _, buyer, _, cid, _ = chat
    with factory.begin() as db:
        user = db.get(User, buyer)
        assert (
            http._mark_read(db, SimpleNamespace(id=cid, message_version=3), user) == 3
        )
        assert (
            http._mark_read(db, SimpleNamespace(id=cid, message_version=1), user) == 3
        )
    with factory.begin() as db:
        assert db.get(ConversationRead, (cid, buyer)).last_read_version == 3


def test_different_viewers_have_independent_read_cursors(chat):
    factory, seller, buyer, _, cid, _ = chat
    with factory.begin() as db:
        http._mark_read(
            db, SimpleNamespace(id=cid, message_version=3), db.get(User, buyer)
        )
        http._mark_read(
            db, SimpleNamespace(id=cid, message_version=1), db.get(User, seller)
        )
    with factory.begin() as db:
        assert db.get(ConversationRead, (cid, buyer)).last_read_version == 3
        assert db.get(ConversationRead, (cid, seller)).last_read_version == 1


def test_concurrent_store_creation_allocates_distinct_slugs(storefronts):
    _, create = storefronts
    prefix = uuid4().hex[:8]
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(create, (prefix + " X&Y", prefix + " X Y")))
    assert len({slug for _, slug in results}) == 2


def test_populated_slug_downgrade_preserves_url_mappings(chat):
    import importlib

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import InternalError

    migration = importlib.import_module(
        "api.v1.database.migrations.versions.d02s20261205_store_slugs"
    )
    with pytest.raises(InternalError, match="Preserve storefront URL mappings"):
        with chat[0].begin() as db:
            with Operations.context(MigrationContext.configure(db.connection())):
                migration.downgrade()
