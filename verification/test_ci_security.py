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


def test_full_history_secret_gate_is_required_and_uses_no_provider_secrets():
    jobs = workflow()["jobs"]
    assert "secret-scan" in jobs["build"]["needs"]
    job = jobs["secret-scan"]
    assert "secrets." not in str(job)
    checkout = next(
        s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")
    )
    assert checkout["with"]["fetch-depth"] == 0
    assert any("verify_security_canary.py" in s.get("run", "") for s in job["steps"])
    assert any("security_scan.py secrets" in s.get("run", "") for s in job["steps"])
    assert all(not s.get("continue-on-error", False) for s in job["steps"])


def test_image_scan_cannot_be_skipped_before_deployment_and_uses_push_digest():
    steps = workflow()["jobs"]["build"]["steps"]
    build = next(i for i, s in enumerate(steps) if s.get("id") == "build-and-push")
    scan = next(
        i for i, s in enumerate(steps) if "security_scan.py image" in s.get("run", "")
    )
    assert scan > build
    assert "if" not in steps[scan] and not steps[scan].get("continue-on-error", False)
    assert "steps.build-and-push.outputs.digest" in steps[scan]["env"]["SCAN_IMAGE"]
    assert "github.event_name == 'pull_request'" in steps[scan]["env"]["SCAN_IMAGE"]
    assert any("security_scan.py install trivy" in s.get("run", "") for s in steps)


def test_scan_artifacts_are_only_allowlisted_summaries():
    for name in ["build", "secret-scan"]:
        for step in workflow()["jobs"][name]["steps"]:
            if step.get("uses", "").startswith("actions/upload-artifact@"):
                assert step["with"]["path"] in [
                    "secret-scan-summary.json",
                    "image-scan-summary.json",
                ]
                assert step["with"]["retention-days"] == 14
