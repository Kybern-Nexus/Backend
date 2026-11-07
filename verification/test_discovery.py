"""Explicit discovery choices, consent/ownership and real scoped PostgreSQL/ES queries."""

import os
from verification.isolation import test_search_url as isolated_search_url

# ruff: noqa: F401,F811
from datetime import timedelta
from uuid import uuid4
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import select, delete, func
from verification.test_catalog import catalog, seeded, identity, work
from verification.test_search_media import search_index
from api.modules.discovery import service as s, schemas, http
from api.modules.discovery.models import DiscoveryPreferences, DiscoverySignal
from api.modules.catalog.models import CatalogProduct
from api.modules.search.models import SearchState
from api.modules.search import pipeline
from api.infrastructure.jobs.models import (
    OutboxEvent,
    InboxReceipt,
    WorkReplayAudit,
    utcnow,
)
from api.infrastructure.identity import sessions
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.boundary import BrowserBoundary
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType
from api.v1.database import db as database
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def discovery(catalog):
    factory, actor, near_store = catalog
    owners, stores = [uuid4(), uuid4()], [uuid4(), uuid4()]
    with factory.begin() as db:
        near = db.get(Store, near_store)
        near.location, near.discovery_state = "Explicit Ikeja Lagos", "Lagos"
        near.latitude, near.longitude = 6.6, 3.35
        for owner, store_id, label in zip(owners, stores, ["Far Abuja", "Unlocated"]):
            db.add(
                User(
                    id=owner,
                    first_name="Synthetic",
                    last_name="Discovery",
                    email=f"discovery-{owner}@example.test",
                    role=RoleType.MERCHANT,
                    email_verified=True,
                )
            )
            db.flush()
            db.add(
                Store(
                    id=store_id,
                    owner_id=owner,
                    store_name=f"Synthetic discovery {store_id}",
                    location=label,
                    address=label,
                    discovery_state="FCT" if label == "Far Abuja" else None,
                    latitude=9.0765 if label == "Far Abuja" else None,
                    longitude=7.3986 if label == "Far Abuja" else None,
                )
            )
    near_product = seeded(
        catalog, name="Discovery shared rice near", category="Fashion"
    )[0]
    far_product = seeded(
        (factory, owners[0], stores[0]),
        name="Discovery shared rice far",
        category="Electronics",
    )[0]
    unknown_product = seeded(
        (factory, owners[1], stores[1]),
        name="Discovery shared rice unlocated",
        category="Home",
    )[0]
    try:
        yield {
            "factory": factory,
            "actor": actor,
            "other": owners[0],
            "near_store": near_store,
            "far_store": stores[0],
            "near": near_product,
            "far": far_product,
            "unknown": unknown_product,
        }
    finally:
        with factory.begin() as db:
            db.execute(
                delete(DiscoverySignal).where(
                    DiscoverySignal.user_id.in_([actor, *owners])
                )
            )
            db.execute(
                delete(DiscoveryPreferences).where(
                    DiscoveryPreferences.user_id.in_([actor, *owners])
                )
            )
            products = list(
                db.scalars(
                    select(CatalogProduct.id).where(CatalogProduct.store_id.in_(stores))
                )
            )
            db.execute(delete(CatalogProduct).where(CatalogProduct.id.in_(products)))
            db.execute(delete(Store).where(Store.id.in_(stores)))
            events = select(OutboxEvent.id).where(
                OutboxEvent.refs["product_id"].astext.in_([str(p) for p in products])
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(SearchState).where(SearchState.store_id.in_(stores)))
            db.execute(delete(User).where(User.id.in_(owners)))


def ids(result):
    return [item["id"] for item in result["items"]]


def test_preferences_rank_only_explicit_interests_and_reset_to_general(discovery):
    d = discovery
    with d["factory"].begin() as db:
        general = s.feed(db)
        assert all(str(d[key]) in ids(general) for key in ("near", "far", "unknown"))
        initial = s.preferences(db, d["actor"])
        assert initial["revision"] == 0 and not initial["personalization_enabled"]
        saved = s.update_preferences(
            db,
            d["actor"],
            schemas.UpdatePreferences(
                expected_revision=0, interests=["Fashion"], personalization_enabled=True
            ),
        )
        for_you = s.feed(db, user_id=d["actor"], mode="for_you")
        assert ids(for_you)[0] == str(d["near"]) and for_you["personalized"]
        latest = s.feed(db, user_id=d["actor"], mode="latest")
        assert ids(latest).index(str(d["far"])) < ids(latest).index(str(d["near"]))
        assert not latest["personalized"]
        assert s.preferences(db, d["other"])["interests"] == []
        s.reset_preferences(db, d["actor"], saved["revision"])
        assert s.preferences(db, d["actor"])["interests"] == []
        assert not s.feed(db, user_id=d["actor"], mode="for_you")["personalized"]


def test_explicit_locality_state_geo_and_store_scope_never_widen(discovery):
    d = discovery
    with d["factory"].begin() as db:
        s.update_preferences(
            db,
            d["actor"],
            schemas.UpdatePreferences(
                expected_revision=0,
                interests=["Fashion"],
                location="Explicit Ikeja Lagos",
                personalization_enabled=True,
            ),
        )
        assert ids(s.feed(db, user_id=d["actor"])) == [str(d["near"])]
        assert ids(s.feed(db, explicit_scope=schemas.Scope(state="FCT"))) == [
            str(d["far"])
        ]
        assert (
            ids(s.feed(db, explicit_scope=schemas.Scope(location="Unknown locality")))
            == []
        )
        assert ids(
            s.feed(db, explicit_scope=schemas.Scope(latitude=6.6, longitude=3.35))
        ) == [str(d["near"])]
        assert (
            ids(s.feed(db, explicit_scope=schemas.Scope(latitude=0, longitude=0))) == []
        )
        # Store browsing is exclusive and does not inherit marketplace locality.
        assert ids(
            s.feed(db, user_id=d["actor"], store_id=d["far_store"], mode="for_you")
        ) == [str(d["far"])]
        assert (
            ids(
                s.feed(
                    db,
                    store_id=d["far_store"],
                    explicit_scope=schemas.Scope(location="Explicit Ikeja Lagos"),
                )
            )
            == []
        )
        assert str(d["unknown"]) in ids(
            s.feed(db, user_id=d["actor"], explicit_scope=schemas.Scope())
        )


def test_geo_distance_wraps_dateline_and_does_not_infer_missing_coordinates(discovery):
    d = discovery
    with d["factory"].begin() as db:
        store = db.get(Store, d["near_store"])
        store.latitude, store.longitude = 0, -179.9
        db.flush()
        assert ids(
            s.feed(
                db,
                explicit_scope=schemas.Scope(latitude=0, longitude=179.9, radius_km=30),
            )
        ) == [str(d["near"])]
        store.latitude, store.longitude = 89, 120
        db.flush()
        assert ids(
            s.feed(
                db,
                explicit_scope=schemas.Scope(latitude=90, longitude=0, radius_km=150),
            )
        ) == [str(d["near"])]
        assert str(d["unknown"]) not in ids(
            s.feed(
                db, explicit_scope=schemas.Scope(latitude=0, longitude=0, radius_km=500)
            )
        )


def test_signals_are_opt_in_bounded_product_facts_and_private(discovery, monkeypatch):
    d = discovery
    with d["factory"].begin() as db:
        body = schemas.Signal(product_id=d["near"], kind="save")
        assert s.record_signal(db, d["actor"], body)["recorded"] is False
        s.update_preferences(
            db,
            d["actor"],
            schemas.UpdatePreferences(
                expected_revision=0, personalization_enabled=True
            ),
        )
        monkeypatch.setattr(s, "SIGNAL_LIMIT", 2)
        for kind in ("view", "like", "save"):
            s.record_signal(
                db, d["actor"], schemas.Signal(product_id=d["near"], kind=kind)
            )
        assert (
            db.scalar(
                select(func.count())
                .select_from(DiscoverySignal)
                .where(DiscoverySignal.user_id == d["actor"])
            )
            == 2
        )
        s.record_signal(db, d["actor"], body)
        assert (
            db.scalar(
                select(func.count())
                .select_from(DiscoverySignal)
                .where(DiscoverySignal.user_id == d["actor"])
            )
            == 2
        )
        assert ids(s.feed(db, user_id=d["actor"], mode="for_you"))[0] == str(d["near"])
        assert not s.feed(db, user_id=d["other"], mode="for_you")["personalized"]
        assert not s.feed(db, user_id=d["actor"], mode="latest")["personalized"]
        prefs = s.preferences(db, d["actor"])
        s.update_preferences(
            db,
            d["actor"],
            schemas.UpdatePreferences(
                expected_revision=prefs["revision"], personalization_enabled=False
            ),
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(DiscoverySignal)
                .where(DiscoverySignal.user_id == d["actor"])
            )
            == 0
        )
    with pytest.raises(ValidationError):
        schemas.Signal(
            product_id=d["near"], kind="save", category="Forged", weight=1000
        )


def test_expired_signals_are_ignored_and_reset_clears_all(discovery):
    d = discovery
    with d["factory"].begin() as db:
        prefs = s.update_preferences(
            db,
            d["actor"],
            schemas.UpdatePreferences(
                expected_revision=0, personalization_enabled=True
            ),
        )
        db.add(
            DiscoverySignal(
                user_id=d["actor"],
                product_id=d["near"],
                kind="save",
                updated_at=utcnow() - timedelta(days=31),
            )
        )
        db.flush()
        assert not s.feed(db, user_id=d["actor"], mode="for_you")["personalized"]
        s.reset_preferences(db, d["actor"], prefs["revision"])
        assert (
            db.scalar(
                select(func.count())
                .select_from(DiscoverySignal)
                .where(DiscoverySignal.user_id == d["actor"])
            )
            == 0
        )


def test_guest_explicit_interests_do_not_create_persistent_identity(discovery):
    d = discovery
    with d["factory"]() as db:
        before = db.scalar(select(func.count()).select_from(DiscoveryPreferences))
        response = s.feed(
            db, mode="for_you", interests=["Fashion"], personalization_enabled=True
        )
        assert ids(response)[0] == str(d["near"]) and response["personalized"]
        assert (
            db.scalar(select(func.count()).select_from(DiscoveryPreferences)) == before
        )


def test_http_preferences_csrf_private_headers_input_bounds_and_merchant_location(
    discovery,
):
    d = discovery
    app = FastAPI()
    app.include_router(http.router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def session():
        with d["factory"]() as db:
            yield db

    app.dependency_overrides[database.get_db] = session
    with d["factory"].begin() as db:
        pair = sessions.create(db, db.get(User, d["actor"]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        assert client.get("/api/v1/discovery/preferences").status_code == 401
        general = client.get("/api/v1/discovery/products")
        assert (
            general.status_code == 200
            and "no-store" in general.headers["cache-control"]
        )
        assert (
            client.get(
                "/api/v1/discovery/products",
                params={"latitude": "nan", "longitude": "0"},
            ).status_code
            == 422
        )
        assert (
            client.get(
                "/api/v1/discovery/products", params={"latitude": 91, "longitude": 0}
            ).status_code
            == 422
        )
        assert (
            client.get(
                "/api/v1/discovery/products", params={"state": "Invented state"}
            ).status_code
            == 422
        )
        assert (
            client.get(
                "/api/v1/discovery/products", params={"radius_km": 20}
            ).status_code
            == 422
        )
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        body = {
            "expected_revision": 0,
            "interests": ["Fashion"],
            "personalization_enabled": True,
        }
        assert client.put("/api/v1/discovery/preferences", json=body).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        saved = client.put("/api/v1/discovery/preferences", json=body, headers=headers)
        assert saved.status_code == 200 and "no-store" in saved.headers["cache-control"]
        assert client.get("/api/v1/discovery/preferences").json() == saved.json()
        assert (
            client.put(
                "/api/v1/discovery/preferences",
                json={**body, "interests": ["Electronics"]},
                headers=headers,
            ).status_code
            == 409
        )
        assert (
            client.put(
                "/api/v1/discovery/preferences",
                json={**body, "user_id": str(d["other"])},
                headers=headers,
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/api/v1/discovery/merchant-location",
                json={"state": "Lagos", "latitude": 6.6},
                headers=headers,
            ).status_code
            == 422
        )
        result = client.put(
            "/api/v1/discovery/merchant-location",
            json={"state": "Lagos", "latitude": 6.5, "longitude": 3.3},
            headers=headers,
        )
        assert result.status_code == 200 and result.json()["latitude"] == 6.5
        choices = client.get("/api/v1/discovery/options").json()
        assert "Fashion" in choices["categories"] and "Lagos" in choices["states"]
        assert "Explicit Ikeja Lagos" in choices["locations"]
        assert client.post(
            "/api/v1/discovery/signals",
            json={"product_id": str(d["far"]), "kind": "save"},
            headers=headers,
        ).json()["recorded"]
        assert (
            client.post(
                "/api/v1/discovery/preferences/reset",
                json={"expected_revision": saved.json()["revision"]},
                headers=headers,
            ).json()["interests"]
            == []
        )


def test_real_elasticsearch_discovery_scope_and_current_db_rehydration(
    discovery, search_index, monkeypatch
):
    d = discovery
    adapter, prefix = search_index
    monkeypatch.setattr(settings, "SEARCH_URL", SecretStr(isolated_search_url(os.environ)))
    monkeypatch.setattr(settings, "SEARCH_API_KEY", SecretStr(""))
    name = pipeline.ensure(d["factory"], adapter)
    for key in ("near", "far", "unknown"):
        pipeline.deliver(d["factory"], adapter, d[key])
    adapter.refresh(name)
    with d["factory"]() as db:
        near = s.feed(
            db,
            q="Discovery shared rice",
            explicit_scope=schemas.Scope(latitude=6.6, longitude=3.35),
        )
        assert ids(near) == [str(d["near"])]
        assert near["consistency"] == "eventual"
        assert ids(
            s.feed(
                db, q="Discovery shared rice", explicit_scope=schemas.Scope(state="FCT")
            )
        ) == [str(d["far"])]
        assert (
            ids(
                s.feed(
                    db,
                    q="Discovery shared rice",
                    store_id=d["far_store"],
                    category="Fashion",
                )
            )
            == []
        )
        assert (
            ids(
                s.feed(
                    db,
                    q="Discovery shared rice",
                    explicit_scope=schemas.Scope(location="Missing locality"),
                )
            )
            == []
        )
    with d["factory"].begin() as db:
        db.get(CatalogProduct, d["near"]).state = "draft"
    with d["factory"]() as db:
        assert (
            ids(
                s.feed(
                    db,
                    q="Discovery shared rice",
                    explicit_scope=schemas.Scope(latitude=6.6, longitude=3.35),
                )
            )
            == []
        )
    # Remove this test's active projection pointer before fixture index cleanup.
    from api.modules.search.models import SearchGeneration

    with d["factory"].begin() as db:
        db.execute(
            delete(SearchGeneration).where(
                SearchGeneration.name.startswith(prefix, autoescape=True)
            )
        )


def test_private_conversations_and_negotiations_never_influence_discovery(discovery):
    from sqlalchemy import event
    from api.modules.conversations.models import Conversation, NegotiationSession
    from api.modules.conversations.service import append
    from api.modules.catalog.models import CatalogVariant, CatalogUnit
    import json

    d = discovery
    with d["factory"]() as db:
        transaction = db.begin()
        try:
            s.update_preferences(
                db,
                d["actor"],
                schemas.UpdatePreferences(
                    expected_revision=0,
                    interests=["Fashion"],
                    personalization_enabled=True,
                ),
            )
            before = ids(s.feed(db, user_id=d["actor"], mode="for_you"))
            conversation = Conversation(store_id=d["far_store"], buyer_id=d["actor"])
            db.add(conversation)
            db.flush()
            variant = db.scalar(
                select(CatalogVariant).where(CatalogVariant.product_id == d["far"])
            )
            unit = db.scalar(
                select(CatalogUnit).where(CatalogUnit.variant_id == variant.id)
            )
            negotiation = NegotiationSession(
                conversation_id=conversation.id,
                product_id=d["far"],
                variant_id=variant.id,
                unit_id=unit.id,
                quantity=1,
            )
            db.add(negotiation)
            db.flush()
            append(
                db,
                conversation,
                d["actor"],
                "buyer",
                "Private canary: I only want Electronics, never Fashion.",
                negotiation_id=negotiation.id,
            )
            statements = []
            connection = db.connection()

            def capture(conn, cursor, statement, parameters, context, executemany):
                statements.append(statement.lower())

            event.listen(connection, "before_cursor_execute", capture)
            try:
                result = s.feed(db, user_id=d["actor"], mode="for_you")
            finally:
                event.remove(connection, "before_cursor_execute", capture)
            assert ids(result) == before
            assert "Private canary" not in json.dumps(result)
            assert not any(
                table in statement
                for statement in statements
                for table in (
                    "store_conversations",
                    "store_conversation_messages",
                    "store_negotiation_sessions",
                    "store_context_facts",
                    "pricepal_decisions",
                )
            )
        finally:
            transaction.rollback()
