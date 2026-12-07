"""Trusted snapshot imports preserve dates, privacy and one-time claims."""

# ruff: noqa: F401, F811
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import benefits as b
from api.modules.commerce.benefit_models import (
    BenefitLink,
    MerchantActivation,
    WaitlistEntry,
)
from api.modules.commerce.waitlist_import import (
    reconcile_known_activation,
    volume_records,
)
from api.v1.app.user.models.user_model import User
from verification.test_catalog import catalog, identity, work


def test_both_waitlist_roles_map_to_private_canonical_records():
    joined = (utcnow() - timedelta(days=1)).isoformat()
    rows = [
        {
            "id": str(uuid4()),
            "role": role,
            "email": f"{role}@example.com",
            "createdAt": joined,
            "phone": "private-not-imported",
        }
        for role in ["buyer", "seller"]
    ]
    result = volume_records(rows)
    assert len(result) == 2 and all(
        set(row) == {"email", "joined_at", "source_ref"} for row in result
    )
    assert all(row["joined_at"] == joined for row in result)
    with pytest.raises(ValueError, match="row 2"):
        volume_records([rows[0], dict(rows[0])])
    with pytest.raises(ValueError):
        volume_records([{**rows[0], "createdAt": "2026-01-01T00:00:00"}])


@pytest.mark.integration
def test_late_import_links_original_activation_and_never_restarts_clock(catalog):
    factory, actor, store = catalog
    now = utcnow()
    activated = now - timedelta(days=8)
    try:
        with factory.begin() as db:
            user = db.get(User, actor)
            user.email = user.email.replace("@example.test", "@example.com")
            user.email_verified = True
            db.add(
                MerchantActivation(
                    merchant_id=actor,
                    store_id=store,
                    activated_at=activated,
                    historical_unknown=False,
                )
            )
            b.record_waitlist_entry(
                db,
                email=user.email,
                joined_at=now - timedelta(days=20),
                source_ref="synthetic-late-waitlist",
            )
            assert (
                reconcile_known_activation(db, user.email)
                == "linked_original_activation"
            )
            assert reconcile_known_activation(db, user.email) == "already_linked"
            status = b.merchant_status(db, actor, at=now)
            assert status["activated_at"] == activated
            assert status["waiver_ends_at"] == activated + timedelta(days=30)
            assert db.get(BenefitLink, actor).activated_at == activated
            assert (
                b.merchant_status(db, actor, at=activated + timedelta(days=30))[
                    "waiver_active"
                ]
                is False
            )
    finally:
        with factory.begin() as db:
            db.execute(delete(BenefitLink).where(BenefitLink.merchant_id == actor))
            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id == actor
                )
            )
            db.execute(
                delete(WaitlistEntry).where(
                    WaitlistEntry.source_ref == "synthetic-late-waitlist"
                )
            )


@pytest.mark.integration
def test_unknown_history_and_unverified_email_cannot_claim(catalog):
    factory, actor, store = catalog
    try:
        with factory.begin() as db:
            user = db.get(User, actor)
            user.email = user.email.replace("@example.test", "@example.com")
            b.record_waitlist_entry(
                db,
                email=user.email,
                joined_at=utcnow() - timedelta(days=2),
                source_ref="synthetic-unknown-waitlist",
            )
            db.add(
                MerchantActivation(
                    merchant_id=actor, store_id=store, historical_unknown=True
                )
            )
            user.email_verified = False
            assert (
                reconcile_known_activation(db, user.email)
                == "awaiting_verified_merchant"
            )
            user.email_verified = True
            db.flush()
            assert (
                reconcile_known_activation(db, user.email)
                == "activation_history_requires_review"
            )
            assert db.get(WaitlistEntry, b.email_digest(user.email)).claimed_by is None
    finally:
        with factory.begin() as db:
            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id == actor
                )
            )
            db.execute(
                delete(WaitlistEntry).where(
                    WaitlistEntry.source_ref == "synthetic-unknown-waitlist"
                )
            )


@pytest.mark.integration
def test_volume_cli_dry_run_and_reimport_preserve_original_activation(
    catalog, tmp_path
):
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    factory, actor, store = catalog
    now = utcnow()
    activated = now - timedelta(days=1)
    ids = [uuid4(), uuid4()]
    try:
        with factory.begin() as db:
            user = db.get(User, actor)
            user.email = user.email.replace("@example.test", "@example.com")
            user.email_verified = True
            email = user.email
            db.add(
                MerchantActivation(
                    merchant_id=actor,
                    store_id=store,
                    activated_at=activated,
                    historical_unknown=False,
                )
            )
        snapshot = tmp_path / "private-synthetic-waitlist.json"
        snapshot.write_text(
            json.dumps(
                [
                    {
                        "id": str(ident),
                        "email": mail,
                        "role": role,
                        "createdAt": (now - timedelta(days=2)).isoformat(),
                    }
                    for ident, mail, role in [
                        (ids[0], email, "buyer"),
                        (ids[1], f"{ids[1]}@example.com", "seller"),
                    ]
                ]
            )
        )

        def run(*extra):
            completed = subprocess.run(
                [
                    sys.executable,
                    "scripts/import_merchant_waitlist.py",
                    str(snapshot),
                    "--format",
                    "waitlist-volume",
                    "--reconcile-known-activations",
                    "--expected-count",
                    "2",
                    *extra,
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=os.environ.copy(),
                capture_output=True,
                text=True,
                check=False,
            )
            assert completed.returncode == 0, completed.stderr
            assert email not in completed.stdout + completed.stderr
            return completed.stdout

        assert "dry run" in run()
        with factory() as db:
            assert db.get(WaitlistEntry, b.email_digest(email)) is None
            assert db.get(MerchantActivation, actor).waitlist_digest is None
        assert "linked_original_activation" in run("--apply")
        assert "already_linked" in run("--apply")
        with factory() as db:
            assert db.get(MerchantActivation, actor).activated_at == activated
            assert db.get(WaitlistEntry, b.email_digest(email)).claimed_by == actor
    finally:
        with factory.begin() as db:
            db.execute(delete(BenefitLink).where(BenefitLink.merchant_id == actor))
            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id == actor
                )
            )
            db.execute(
                delete(WaitlistEntry).where(
                    WaitlistEntry.source_ref.in_(
                        ["martsplaza-waitlist:" + str(i) for i in ids]
                    )
                )
            )
