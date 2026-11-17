"""Location aliases are textual hints, never exact pins or wider-radius authority."""

# ruff: noqa: F401,F811
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from verification.test_discovery import discovery, catalog, identity, work
from verification.test_catalog import seeded
from api.modules.discovery import schemas
from api.modules.discovery import service as discovery_service
from api.modules.discovery.locations import inferred_state
from api.modules.catalog.models import CatalogProduct
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.managers.store_manager import StoreManager
from api.v1.app.store.schemas.requests.store import (
    StoreCreateRequest,
    StoreUpdateRequest,
)
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType
from api.infrastructure.jobs.models import utcnow


@pytest.mark.parametrize(
    "label,expected",
    [
        ("University Road", None),
        ("General store", None),
        ("Ibadan", "Oyo"),
        ("Victoria Island, Lagos", "Lagos"),
        ("VI, Lagos", "Lagos"),
        ("Aba", "Abia"),
        ("Ore", "Ondo"),
        ("Lagos Road, Ibadan", None),
        ("Minna, Niger", "Niger"),
    ],
)
def test_aliases_are_bounded_and_ambiguous_addresses_need_merchant_choice(
    label, expected
):
    assert inferred_state(label) == expected


@pytest.mark.parametrize(
    "model,fields",
    [
        (StoreCreateRequest, {"latitude": 6.5}),
        (StoreCreateRequest, {"latitude": float("nan"), "longitude": 3}),
        (StoreCreateRequest, {"latitude": 6.5, "longitude": float("inf")}),
        (StoreUpdateRequest, {"latitude": 6.5}),
        (StoreUpdateRequest, {"latitude": None}),
        (StoreUpdateRequest, {"latitude": None, "longitude": 3}),
        (StoreUpdateRequest, {"discovery_state": "Unknown state"}),
    ],
)
def test_store_requests_reject_unpaired_nonfinite_or_unrecognized_discovery(
    model, fields
):
    if model is StoreCreateRequest:
        fields = {"store_name": "Synthetic", "location": "Ikeja", **fields}
    with pytest.raises(ValidationError):
        model.model_validate(fields)


@pytest.mark.integration
def test_state_aliases_preserve_explicit_facts_and_exact_location_scope(discovery):
    d = discovery
    with d["factory"].begin() as db:
        unknown_store = db.get(Store, db.get(CatalogProduct, d["unknown"]).store_id)
        unknown_store.location = unknown_store.address = "University Road, Ibadan"
        # An explicit state wins over road names or old address labels.
        far = db.get(Store, d["far_store"])
        far.location = far.address = "Lagos Road, Abuja"
        assert [
            p["id"]
            for p in discovery_service.feed(
                db, explicit_scope=schemas.Scope(state="Lagos")
            )["items"]
        ] == [str(d["near"])]
        assert [
            p["id"]
            for p in discovery_service.feed(
                db, explicit_scope=schemas.Scope(state="Oyo")
            )["items"]
        ] == [str(d["unknown"])]
        assert not discovery_service.feed(
            db, explicit_scope=schemas.Scope(state="Ondo")
        )["items"]
        assert not discovery_service.feed(
            db, explicit_scope=schemas.Scope(location="Ibadan")
        )["items"]
        assert not discovery_service.feed(
            db, explicit_scope=schemas.Scope(location="%")
        )["items"]
        assert [
            p["id"]
            for p in discovery_service.feed(
                db, explicit_scope=schemas.Scope(location="university road, IBADAN")
            )["items"]
        ] == [str(d["unknown"])]
        unknown_store.location = unknown_store.address = "Lagos Road, Ibadan"
        assert not discovery_service.feed(
            db, explicit_scope=schemas.Scope(state="Oyo")
        )["items"]


@pytest.mark.integration
def test_radius_does_not_admit_unpinned_or_out_of_radius_state_aliases(discovery):
    d = discovery
    with d["factory"].begin() as db:
        unknown = db.get(Store, db.get(CatalogProduct, d["unknown"]).store_id)
        unknown.discovery_state = "Lagos"
        unknown.location = unknown.address = "Ikeja, Lagos"
        scope = schemas.Scope(latitude=6.6, longitude=3.35, radius_km=1)
        assert [
            p["id"] for p in discovery_service.feed(db, explicit_scope=scope)["items"]
        ] == [str(d["near"])]
        unknown.latitude, unknown.longitude = 6.62, 3.35
        assert [
            p["id"] for p in discovery_service.feed(db, explicit_scope=scope)["items"]
        ] == [str(d["near"])]


@pytest.mark.integration
def test_latest_is_chronological_while_for_you_preserves_store_diversity(discovery):
    d = discovery
    extra = seeded(
        (d["factory"], d["actor"], d["near_store"]), name="Second near find"
    )[0]
    now = utcnow()
    with d["factory"].begin() as db:
        for ident, age in [
            (extra, 0),
            (d["near"], 1),
            (d["far"], 2),
            (d["unknown"], 3),
        ]:
            db.get(CatalogProduct, ident).created_at = now - timedelta(minutes=age)
        latest = discovery_service.feed(db, mode="latest")
        assert [p["id"] for p in latest["items"]][:2] == [str(extra), str(d["near"])]
        diverse = discovery_service.feed(db, mode="for_you")
        assert [p["id"] for p in diverse["items"]] == [
            str(extra),
            str(d["far"]),
            str(d["unknown"]),
            str(d["near"]),
        ]
        assert latest["ordering"] == "latest" and diverse["ordering"] == "diverse"
        assert not diverse["personalized"]
        first = discovery_service.feed(db, mode="for_you", page=1, size=2)
        second = discovery_service.feed(db, mode="for_you", page=2, size=2)
        assert [p["id"] for p in first["items"] + second["items"]] == [
            p["id"] for p in diverse["items"]
        ]


@pytest.mark.integration
def test_store_create_uses_state_alias_without_centroid_and_explicit_clear_survives(
    identity,
):
    factory, actor = identity
    with factory() as db:
        user = db.get(User, actor)
        user.role = RoleType.MERCHANT
        db.commit()
        manager = StoreManager(user)
        result = manager.create_store(
            StoreCreateRequest(
                store_name=f"Discovery review {uuid4()}", location="Ikeja, Lagos"
            ),
            db,
        )
        data = result["data"]
        store_id = data["id"]
        try:
            assert data["discovery_state"] == "Lagos"
            assert data["latitude"] is None and data["longitude"] is None
            manager.update_store(
                store_id,
                StoreUpdateRequest(
                    latitude=6.6, longitude=3.35, discovery_state="lagos"
                ),
                db,
            )
            cleared = manager.update_store(
                store_id,
                StoreUpdateRequest(latitude=None, longitude=None, discovery_state=None),
                db,
            )["data"]
            assert (
                cleared["latitude"] is None
                and cleared["longitude"] is None
                and cleared["discovery_state"] is None
            )
            unchanged = manager.update_store(
                store_id, StoreUpdateRequest(description="No new location supplied"), db
            )["data"]
            assert unchanged["discovery_state"] is None
            assert unchanged["latitude"] is None and unchanged["longitude"] is None
        finally:
            row = db.get(Store, store_id)
            db.delete(row)
            db.commit()


@pytest.mark.integration
def test_c03a_backfill_never_changes_pins_or_explicit_state(discovery):
    d = discovery
    filename = (
        Path(__file__).resolve().parents[1]
        / "api/v1/database/migrations/versions/c03a20261117a_backfill_store_discovery.py"
    )
    spec = spec_from_file_location("review_discovery_backfill", filename)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with d["factory"].begin() as db:
        near = db.get(Store, d["near_store"])
        near.discovery_state = "FCT"
        near.location = near.address = "Ikeja, Lagos"
        far = db.get(Store, d["far_store"])
        far.discovery_state = None
        far.location = far.address = "Akure, Ondo"
        unknown = db.get(Store, db.get(CatalogProduct, d["unknown"]).store_id)
        unknown.location = unknown.address = "University Road"
        pins = {row.id: (row.latitude, row.longitude) for row in [near, far, unknown]}

        class Execute:
            @staticmethod
            def execute(statement):
                from sqlalchemy import text

                db.execute(text(statement))

        previous = migration.op
        migration.op = Execute()
        try:
            migration.upgrade()
        finally:
            migration.op = previous
        db.expire_all()
        assert db.get(Store, near.id).discovery_state == "FCT"
        assert db.get(Store, far.id).discovery_state == "Ondo"
        assert db.get(Store, unknown.id).discovery_state is None
        for ident, coords in pins.items():
            row = db.get(Store, ident)
            assert (row.latitude, row.longitude) == coords
