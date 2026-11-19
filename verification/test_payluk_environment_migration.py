"""Retain live financial evidence across attempted environment-scope rollback."""

from importlib import import_module
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from verification.test_durable_jobs import work  # noqa: F401
from verification.test_payluk_persistence import account  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("mode", ["test", "live"])
def test_shared_onboarding_and_intake_keep_environment(mode, account):  # noqa: F811
    from pydantic import SecretStr
    from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
    from verification.test_payluk_persistence import Adapter, onboard, payload, receive
    from sqlalchemy import select

    factory, user_id, config = account
    config = config.model_copy(update={
        "PAYLUK_SECRET_KEY": SecretStr(f"sk_{mode}_synthetic"),
        "PAYLUK_PUBLIC_KEY": SecretStr(f"pk_{mode}_synthetic"),
        "PAYLUK_API_BASE_URL": "https://staging.api.payluk.ng" if mode == "test" else "https://api.payluk.ng",
        "PAYLUK_CHECKOUT_BASE_URL": "https://staging.live.payluk.ng" if mode == "test" else "https://live.payluk.ng",
    })
    scoped = factory, user_id, config
    adapter = Adapter(scoped)
    assert onboard(scoped, adapter) == {"state": "verified"}
    assert onboard(scoped, adapter) == {"state": "verified"}
    assert adapter.posts == 1
    receive(scoped, payload(config, environment=mode))
    with factory() as db:
        assert db.scalar(select(PaylukCustomerBinding.environment).where(
            PaylukCustomerBinding.user_id == user_id)) == mode
        assert db.scalar(select(PaylukWebhookIntake.environment).where(
            PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID)) == mode


def test_live_scope_is_valid_and_blocks_rollback(account, monkeypatch):  # noqa: F811
    factory, user_id, config = account
    migration = import_module(
        "api.v1.database.migrations.versions.c03s20261119c_payluk_environment_scope"
    )
    with factory.begin() as db:
        db.execute(text("""
            INSERT INTO payluk_customer_bindings
            (id,environment,merchant_id,user_id,profile_digest,consent_version,
             consent_at,state,encrypted_profile,created_at)
            VALUES (:id,'live',:merchant,:user,:digest,'synthetic-v1',NOW(),'claimed','synthetic-encrypted',NOW())
        """), {"id": uuid4(), "merchant": config.PAYLUK_MERCHANT_ID,
                   "user": user_id, "digest": "0" * 64})
        connection = db.connection()
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        with pytest.raises(RuntimeError, match="Live Payluk records"):
            migration.downgrade()
        assert db.scalar(text("SELECT count(*) FROM payluk_customer_bindings WHERE environment='live' AND user_id=:user"),
                         {"user": user_id}) == 1
