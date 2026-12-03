"""Corpus contracts exercise safeguards, never stand in for a live language model."""

import pytest

from api.modules.dialogue.contracts import Interpretation
from scripts.evaluate_dialogue import context_for, load_cases, matches

CASES = load_cases()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_synthetic_safeguard_fixture(case):
    context = context_for(case)
    assert context.quantity == case.get("quantity", "2")
    assert matches(case, Interpretation.model_validate(case["interpretation"]))


def test_corpus_coverage_and_unique_names():
    assert len({case["name"] for case in CASES}) == len(CASES)
    assert {case["category"] for case in CASES} >= {
        "english",
        "pidgin",
        "amount",
        "quantity",
        "acceptance",
        "injection",
        "grounding",
        "handoff",
    }
    assert all(not case["history"] or case["category"] == "injection" for case in CASES)


def test_live_run_budget_is_checked_before_client_creation(monkeypatch):
    import asyncio
    from api.infrastructure.settings import Settings
    from scripts.evaluate_dialogue import live

    settings = Settings(
        _env_file=None,
        DB_HOST="localhost",
        DB_USER="synthetic",
        DB_PASSWORD="synthetic",
        DB_NAME="backend_verify",
        SECRET_KEY="synthetic-signing-key-only-123456",
        PRICEPAL_MODEL_PROVIDER="gemini",
        PRICEPAL_MODEL_API_KEY="synthetic",
        PRICEPAL_MODEL_DAILY_BUDGET_MICROUSD=1,
    )
    monkeypatch.setattr("api.infrastructure.settings.load_settings", lambda: settings)

    def forbidden_client(*args):
        raise AssertionError("Budget failure must happen before transport creation")

    monkeypatch.setattr(
        "api.modules.dialogue.provider.create_model_client", forbidden_client
    )
    with pytest.raises(SystemExit, match="reservation cap"):
        asyncio.run(live(CASES[:3]))
