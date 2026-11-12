"""Workflow supply-chain checks; no provider/network or deployment execution."""

from pathlib import Path

import pytest
import yaml

from scripts.check_ci_actions import violations


@pytest.mark.parametrize(
    "reference",
    [
        "actions/checkout@v4",
        "vendor/action@main",
        "vendor/action@123abcd",
        "docker://image:latest",
        "./local-action",
        "${{ inputs.action }}",
    ],
)
def test_mutable_or_unreviewed_action_references_are_rejected(reference):
    assert violations(f"steps:\n  - uses: {reference}\n") == [2]


@pytest.mark.parametrize("quoted", [False, True])
def test_full_commit_with_version_comment_is_accepted(quoted):
    reference = "actions/checkout@" + "a" * 40
    if quoted:
        reference = f"'{reference}'"
    assert violations(f"  - uses: {reference} # reviewed version\n") == []


def workflow():
    return yaml.safe_load(Path(".github/workflows/build.yaml").read_text())


def test_ci_keeps_pr_runs_read_only_and_secrets_out_of_verification():
    data = workflow()
    # PyYAML uses YAML 1.1, in which the unquoted GitHub key `on` becomes True.
    triggers = data.get("on", data.get(True))
    assert "pull_request_target" not in triggers
    assert data["permissions"] == {"contents": "read"}
    for name in ["verify", "security"]:
        assert "secrets." not in str(data["jobs"][name])
    for job in data["jobs"].values():
        assert 0 < job["timeout-minutes"] <= 45
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False


def test_publication_requires_verification_and_secrets_remain_push_only():
    jobs = workflow()["jobs"]
    assert set(jobs["build"]["needs"]) >= {"verify", "security"}
    assert jobs["deploy"]["needs"] == "build"
    for name in ["build", "deploy", "sonarqube"]:
        for step in jobs[name]["steps"]:
            if "secrets." in str(step):
                assert "github.event_name == 'push'" in step["if"]
    image = next(s for s in jobs["build"]["steps"] if s.get("id") == "build-and-push")
    assert image["with"]["push"] == "${{ github.event_name != 'pull_request' }}"
    assert image["with"]["provenance"] == "${{ github.event_name != 'pull_request' }}"
    assert image["with"]["sbom"] == "${{ github.event_name != 'pull_request' }}"


@pytest.mark.parametrize(
    "source",
    [
        'steps: [{"uses": "actions/checkout@v4"}]',
        "jobs:\n  build:\n    uses: owner/repo/.github/workflows/build.yml@main",
        "steps:\n - uses: vendor/action@main\n   uses: vendor/action@" + "a" * 40,
        "steps: [{uses: [not-a-scalar]}]",
        "steps: [",
    ],
)
def test_yaml_variants_cannot_hide_mutable_or_invalid_references(source):
    assert violations(source)
