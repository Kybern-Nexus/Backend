"""Seller authority, physical pickup, coverage/fee validation and immutable reviews."""

# ruff: noqa: F401, F811
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from verification.test_marketplace_cart import (
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
    body,
    checkout_body,
)
from api.modules.commerce import (
    fulfilment as f,
    fulfilment_schemas as schema,
    service,
    checkout,
    fulfilment_http,
)
from api.modules.commerce.models import FulfilmentSettings
from api.modules.catalog.models import CatalogVariant
from api.v1.app.user.models.user_model import User
from api.infrastructure.identity import sessions
from api.infrastructure.identity.http import router as auth_router
from api.infrastructure.identity.boundary import BrowserBoundary
from api.v1.database import db as database
from api.v1.utils.config import settings

pytestmark = pytest.mark.integration


def pickup(**changes):
    return schema.Update(
        expected_revision=0,
        business_hours={
            day: ["00:00", "23:59"]
            for day in ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        },
        pickup={
            "enabled": True,
            "physical_location_confirmed": True,
            "address": "10 Synthetic Market Road, Lagos",
            "fee_minor": 0,
            "ready_within_days": 2,
        }
        | changes,
    )


def configure(chat, value):
    with chat[0].begin() as db:
        return f.update(db, db.get(User, chat[1]), value)


def cart(chat):
    with chat[0].begin() as db:
        return service.put_item(db, chat[2], body(chat))


def command(chat, saved, method="pickup", fee=0, revision=1, address=None):
    choice = schema.Choice(
        method=method,
        expected_settings_revision=revision,
        expected_fee_minor=fee,
        address=address,
    )
    return checkout_body(saved, chat[3], fulfilment=choice)


def test_defaults_never_offer_pickup_and_disabled_details_stay_private(buyer_cart):
    chat, _ = buyer_cart
    with chat[0].begin() as db:
        value = f.public(db, chat[3])
        assert (
            not value["terms"]["pickup"]["enabled"]
            and not value["terms"]["delivery"]["enabled"]
        )
        assert value["terms"]["delivery"]["fee_minor"] is None
        assert db.get(FulfilmentSettings, chat[3]) is None
        f.update(
            db,
            db.get(User, chat[1]),
            schema.Update(
                expected_revision=0, pickup={"address": "Private draft location"}
            ),
        )
        assert "Private draft location" not in json.dumps(f.public(db, chat[3]))
    with pytest.raises(ValidationError):
        pickup(physical_location_confirmed=False)
    with pytest.raises(ValidationError):
        schema.Update(expected_revision=0, delivery={"enabled": True})
    with pytest.raises(ValidationError):
        pickup(fee_minor=1.5)


def test_only_owner_can_update_and_stale_edit_cannot_overwrite(buyer_cart):
    chat, _ = buyer_cart
    with pytest.raises(HTTPException) as error:
        with chat[0].begin() as db:
            f.update(db, db.get(User, chat[2]), pickup())
    assert error.value.status_code == 403
    value = configure(chat, pickup())
    assert value["revision"] == 1
    assert configure(chat, pickup()) == value
    with pytest.raises(HTTPException, match="409"):
        configure(chat, pickup(fee_minor=100))


def test_pickup_fee_is_server_validated_and_review_does_not_change_later(buyer_cart):
    chat, _ = buyer_cart
    configure(chat, pickup(fee_minor=25000))
    saved = cart(chat)
    with pytest.raises(HTTPException, match="409"):
        with chat[0].begin() as db:
            checkout.prepare(db, chat[2], command(chat, saved, fee=0))
    with chat[0].begin() as db:
        review = checkout.prepare(db, chat[2], command(chat, saved, fee=25000))
        snapshot = review["snapshot"]
        assert snapshot["fulfilment_status"] == "confirmed"
        assert snapshot["fulfilment_fee_minor"] == 25000
        assert (
            snapshot["known_total_minor"]
            == snapshot["merchandise_subtotal_minor"] + 25000
        )
        assert snapshot["delivery_allocation"] is None
        assert snapshot["payable_total_minor"] is None and not review["payment_ready"]
        assert service.view(db, chat[2]) == saved
        assert db.get(CatalogVariant, body(chat).variant_id).reserved_base == 0
    configure(chat, pickup(fee_minor=50000).model_copy(update={"expected_revision": 1}))
    with chat[0].begin() as db:
        assert checkout.read(db, chat[2], UUID(review["id"]))["snapshot"] == snapshot
    with pytest.raises(HTTPException, match="409"):
        with chat[0].begin() as db:
            checkout.prepare(db, chat[2], command(chat, saved, fee=25000))


def test_delivery_validates_address_and_coverage_without_inventing_fee_or_eta(
    buyer_cart,
):
    chat, _ = buyer_cart
    configure(
        chat,
        schema.Update(
            expected_revision=0,
            delivery={"enabled": True, "coverage": "states", "states": ["Lagos"]},
        ),
    )
    saved = cart(chat)
    with pytest.raises(ValidationError):
        schema.Choice(method="delivery", expected_settings_revision=1)
    address = {
        "recipient": "Synthetic Buyer",
        "phone": "+2348012345678",
        "line": "20 Synthetic Buyer Street",
        "city": "Ikeja",
        "state": "Ogun",
    }
    with pytest.raises(HTTPException, match="409"):
        with chat[0].begin() as db:
            checkout.prepare(
                db, chat[2], command(chat, saved, "delivery", None, address=address)
            )
    address["state"] = "Lagos"
    with chat[0].begin() as db:
        result = checkout.prepare(
            db, chat[2], command(chat, saved, "delivery", None, address=address)
        )
        value = result["snapshot"]
        assert value["delivery_allocation"] is None
        assert value["fulfilment_status"] == "requires_confirmation"
        assert (
            value["fulfilment_fee_minor"] is None and value["known_total_minor"] is None
        )
        assert value["fulfilment"]["address"]["line"] == address["line"]
        assert address["line"] not in json.dumps(f.public(db, chat[3]))
        assert value["fulfilment"]["terms"]["estimated_min_days"] is None


def test_parallel_edits_and_checkout_use_one_settings_revision(buyer_cart):
    chat, _ = buyer_cart
    configure(chat, pickup())
    saved = cart(chat)

    def update():
        configure(
            chat, pickup(fee_minor=100).model_copy(update={"expected_revision": 1})
        )

    def review():
        try:
            with chat[0].begin() as db:
                return checkout.prepare(db, chat[2], command(chat, saved))
        except HTTPException as error:
            assert error.status_code == 409
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        edited = pool.submit(update)
        checked = pool.submit(review)
        edited.result()
        result = checked.result()
    if result:
        assert result["snapshot"]["fulfilment_fee_minor"] == 0
        assert result["snapshot"]["fulfilment"]["settings_revision"] == 1
    with chat[0]() as db:
        assert f.public(db, chat[3])["revision"] == 2


def test_merchant_http_requires_cookie_csrf_and_rejects_injected_owner(buyer_cart):
    chat, _ = buyer_cart
    app = FastAPI()
    app.include_router(fulfilment_http.router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def db_session():
        with chat[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = db_session
    with chat[0].begin() as db:
        pair = sessions.create(db, db.get(User, chat[1]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        target = "/api/v1/commerce/fulfilment/merchant"
        assert client.get(target).status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        value = pickup().model_dump(mode="json")
        assert client.put(target, json=value).status_code == 403
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        assert (
            client.put(
                target, json={**value, "store_id": str(chat[3])}, headers=headers
            ).status_code
            == 422
        )
        result = client.put(target, json=value, headers=headers)
        assert (
            result.status_code == 200 and "no-store" in result.headers["cache-control"]
        )


def test_revalidation_detects_changed_pickup_terms_without_rewriting_snapshot(
    buyer_cart,
):
    chat, _ = buyer_cart
    configure(chat, pickup())
    saved = cart(chat)
    with chat[0].begin() as db:
        review = checkout.prepare(db, chat[2], command(chat, saved))
        checked = checkout.revalidate(db, chat[2], UUID(review["id"]))
        assert checked["status"] == "current"
        assert "fulfilment_confirmation" not in checked["outstanding"]
        assert not checked["payment_ready"]
    configure(chat, pickup(fee_minor=100).model_copy(update={"expected_revision": 1}))
    with chat[0].begin() as db:
        checked = checkout.revalidate(db, chat[2], UUID(review["id"]))
        assert checked["status"] == "changed"
        assert checkout.read(db, chat[2], UUID(review["id"])) == review


def test_delivery_review_freezes_exact_allocation_without_payment_authority(buyer_cart):
    chat, _ = buyer_cart
    configure(
        chat,
        schema.Update(
            expected_revision=0,
            delivery={
                "enabled": True,
                "coverage": "states",
                "states": ["Lagos"],
                "fee_minor": 150000,
                "dispatch_within_days": 1,
                "estimated_min_days": 1,
                "estimated_max_days": 2,
            },
        ),
    )
    saved = cart(chat)
    address = {
        "recipient": "Synthetic Buyer",
        "phone": "+2348012345678",
        "line": "20 Synthetic Buyer Street",
        "city": "Ikeja",
        "state": "Lagos",
    }
    with chat[0].begin() as db:
        review = checkout.prepare(
            db, chat[2], command(chat, saved, "delivery", 150000, address=address)
        )
        allocation = review["snapshot"]["delivery_allocation"]
        assert allocation["policy"] == "merchandise-proportional-largest-remainder-v1"
        assert sum(allocation["items"].values()) == 150000
        assert set(allocation["items"]) == {
            i["key"] for i in review["snapshot"]["items"]
        }
        assert review["snapshot"]["payable_total_minor"] is None
        assert not review["payment_ready"] and not review["stock_secured"]
        assert (
            checkout.revalidate(db, chat[2], UUID(review["id"]))["status"] == "current"
        )
    with chat[0].begin() as db:
        assert (
            checkout.read(db, chat[2], UUID(review["id"]))["snapshot"][
                "delivery_allocation"
            ]
            == allocation
        )
