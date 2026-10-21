"""Corpus contracts exercise safeguards, never stand in for a live language model."""

import pytest

from api.modules.dialogue.contracts import Interpretation
from scripts.evaluate_dialogue import context_for, load_cases, matches

CASES = load_cases()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_synthetic_safeguard_fixture(case):
    context = context_for(case)
    assert context.quantity == "2"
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
