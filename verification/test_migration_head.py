"""Deployment uses upgrade head and must retain one unambiguous migration tip."""

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_deployment_migration_head_is_unambiguous():
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    heads = script.get_heads()
    assert len(heads) == 1, f"Deployment requires one migration head, found {heads}"
    assert script.get_current_head() == heads[0]


def test_application_import_and_admin_openapi_registration():
    from main import app

    assert "/api/v1/admin/finance/cases" in app.openapi()["paths"]
