import json
import sqlite3

import httpx
import pytest

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_customers import (
    CustomerIdentity, CustomerProfile, PaylukUnavailable, StagingCustomers,
)
from scripts.verify_payluk_customers import initialize_journal, verify_fixtures


def profile():
    return CustomerProfile("MartsPlaza", "StagingBuyer", "fixture@example.invalid", "+2348000000001")


def customer(**changes):
    return dict(profile().body(), customerId="a" * 24, status="active",
                permissions={"canBuy": True, "canSell": False}, **changes)


def client(handle):
    return StagingCustomers(
        StagingConfig("sk_test_synthetic", "pk_test_synthetic"),
        transport=httpx.MockTransport(handle),
    )


def page(rows):
    return {"data": rows, "pagination": {"count": len(rows), "isLastPage": True}}


def test_customer_create_and_lookup_require_full_profile_binding_and_hide_data():
    calls = []

    def handle(request):
        calls.append(request)
        assert "customer-id" not in request.headers
        if request.method == "POST":
            assert json.loads(request.content) == profile().body()
            assert "bvn" not in json.loads(request.content)
            return httpx.Response(201, json={"status": 201, "data": customer()})
        data = page([customer()]) if request.url.path == "/v1/customers" else customer()
        return httpx.Response(200, json={"status": 200, "data": data})

    adapter = client(handle)
    try:
        identity = adapter.create_once(profile())
        assert adapter.lookup(profile()) == identity
        assert adapter.verify(identity, profile()) == identity
        assert identity.can_buy and not identity.can_sell
        assert "fixture" not in repr(profile())
        assert "a" * 24 not in repr(identity)
        assert calls[1].url.params["email"] == profile().email
    finally:
        adapter.close()


def test_observed_empty_lookup_envelope_is_absence_only_for_email_lookup():
    adapter = client(lambda request: httpx.Response(400, json={
        "status": False, "message": "No customer found with the provided email",
    }))
    try:
        assert adapter.lookup(profile()) is None
        with pytest.raises(PaylukUnavailable):
            adapter.create_once(profile())
    finally:
        adapter.close()


@pytest.mark.parametrize("field,value", [
    ("email", "other@example.invalid"), ("phone", "08000000009"),
    ("firstname", "Other"), ("customerId", "../../other"),
    ("permissions", {"canBuy": "true", "canSell": True}),
    ("status", "unknown"),
])
def test_customer_mismatch_or_malformed_data_never_binds(field, value):
    data = customer()
    data[field] = value
    adapter = client(lambda request: httpx.Response(200, json={"status": 200, "data": page([data])}))
    try:
        with pytest.raises(PaylukUnavailable, match="requires reconciliation"):
            adapter.lookup(profile())
    finally:
        adapter.close()


@pytest.mark.parametrize("data", [
    page([customer(), customer()]), {"data": []},
    {"data": [], "pagination": {"count": 1, "isLastPage": False}},
])
def test_ambiguous_or_incomplete_lookup_is_not_customer_absence(data):
    adapter = client(lambda request: httpx.Response(200, json={"status": 200, "data": data}))
    try:
        with pytest.raises(PaylukUnavailable):
            adapter.lookup(profile())
    finally:
        adapter.close()


@pytest.mark.parametrize("status", [302, 400, 401, 409, 429, 500])
def test_create_has_no_retry_and_no_provider_error_disclosure(status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=b"private account data", headers={"Location": "https://evil.example"})

    adapter = client(handle)
    try:
        with pytest.raises(PaylukUnavailable) as error:
            adapter.create_once(profile())
        assert "private" not in str(error.value)
        assert len(calls) == 1
    finally:
        adapter.close()


class FixtureClient:
    def __init__(self, db, *, timeout=False):
        self.db, self.timeout = db, timeout
        self.created, self.posts = {}, []

    def lookup(self, value):
        return self.created.get(value.email)

    def create_once(self, value):
        # The irreversible create fence has already committed when I/O starts.
        assert not self.db.in_transaction
        assert self.db.execute("SELECT state FROM fixtures WHERE email=?", (value.email,)).fetchone()[0] == "submitting"
        self.posts.append(value.email)
        identity = CustomerIdentity(("a" if len(self.posts) == 1 else "b") * 24, True, True, True)
        self.created[value.email] = identity
        if self.timeout:
            raise PaylukUnavailable()
        return identity

    def verify(self, identity, value):
        return identity


def test_timed_out_create_is_reconciled_without_a_second_post(tmp_path):
    path = tmp_path / "fixtures.db"
    with sqlite3.connect(path) as db:
        initialize_journal(db)
        adapter = FixtureClient(db, timeout=True)
        first = verify_fixtures(db, adapter, create=True)
        assert all(r["state"] == "reconciliation_required" for r in first["customers"])
        assert len(adapter.posts) == 2
    # Actual reopen proves this is not only an in-memory fence.
    with sqlite3.connect(path) as db:
        adapter.db = db
        result = verify_fixtures(db, adapter, create=True)
        assert all(r["state"] == "verified" for r in result["customers"])
        assert len(adapter.posts) == 2


def test_absent_uncertain_customer_never_permits_another_create(tmp_path):
    with sqlite3.connect(tmp_path / "fixtures.db") as db:
        initialize_journal(db)
        adapter = FixtureClient(db, timeout=True)
        verify_fixtures(db, adapter, create=True)
        adapter.created.clear()
        result = verify_fixtures(db, adapter, create=True)
        assert all(r["state"] == "reconciliation_required" for r in result["customers"])
        assert len(adapter.posts) == 2


def test_default_fixture_run_has_no_creation_side_effects(tmp_path):
    with sqlite3.connect(tmp_path / "fixtures.db") as db:
        initialize_journal(db)
        adapter = FixtureClient(db)
        assert all(r["state"] == "not_created" for r in verify_fixtures(db, adapter)["customers"])
        assert not adapter.posts


def test_fixture_journal_cannot_be_reused_with_another_credential_scope(tmp_path):
    with sqlite3.connect(tmp_path / "fixtures.db") as db:
        initialize_journal(db, credential_scope="a" * 64)
    with sqlite3.connect(tmp_path / "fixtures.db") as db:
        initialize_journal(db, credential_scope="a" * 64)
        with pytest.raises(ValueError, match="scope mismatch"):
            initialize_journal(db, credential_scope="b" * 64)


def test_separate_developer_journals_reuse_stable_synthetic_profiles(tmp_path):
    with sqlite3.connect(tmp_path / "engineer-a.db") as db:
        initialize_journal(db)
        adapter = FixtureClient(db)
        verify_fixtures(db, adapter, create=True)
    with sqlite3.connect(tmp_path / "engineer-b.db") as db:
        initialize_journal(db)
        adapter.db = db
        result = verify_fixtures(db, adapter, create=True)
        assert all(row["state"] == "verified" for row in result["customers"])
        assert len(adapter.posts) == 2
