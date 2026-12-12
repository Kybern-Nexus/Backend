"""Workflow supply-chain checks; no provider/network or deployment execution."""

import re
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


def github_secret(value):
    if isinstance(value, str):
        return any(
            re.search(r"\bsecrets\s*[.\[]", expression)
            for expression in re.findall(r"\$\{\{(.*?)\}\}", value, flags=re.DOTALL)
        )
    if isinstance(value, dict):
        return any(github_secret(item) for item in value.values())
    if isinstance(value, list):
        return any(github_secret(item) for item in value)
    return False


def workflow():
    return yaml.safe_load(Path(".github/workflows/deploy-integration.yaml").read_text())


def test_ci_keeps_pr_runs_read_only_and_secrets_out_of_verification():
    data = workflow()
    # PyYAML uses YAML 1.1, in which the unquoted GitHub key `on` becomes True.
    triggers = data.get("on", data.get(True))
    assert "pull_request_target" not in triggers
    assert data["permissions"] == {"contents": "read"}
    for name in ["verify", "verify-shards", "security"]:
        assert not github_secret(data["jobs"][name])
    for job in data["jobs"].values():
        assert 0 < job["timeout-minutes"] <= 45
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False


def test_publication_requires_verification_and_secrets_remain_push_only():
    jobs = workflow()["jobs"]
    assert set(jobs["build"]["needs"]) >= {"verify", "security"}
    assert jobs["deploy"]["needs"] == "build"
    for name in ["build", "deploy"]:
        for step in jobs[name]["steps"]:
            if github_secret(step):
                assert "github.event_name == 'push'" in step["if"]
    image = next(
        s
        for s in jobs["build-candidate"]["steps"]
        if s.get("uses", "").startswith("docker/build-push-action@")
    )
    assert image["with"]["push"] is False
    assert image["with"]["load"] is True
    publish = next(s for s in jobs["build"]["steps"] if s.get("id") == "publish")
    assert "docker push" in publish["run"]
    assert "github.event_name == 'push'" in publish["if"]
    assert "refs/heads/development" in publish["if"]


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
    assert not github_secret(job)
    checkout = next(
        s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")
    )
    assert checkout["with"]["fetch-depth"] == 0
    assert any("verify_security_canary.py" in s.get("run", "") for s in job["steps"])
    assert any("security_scan.py secrets" in s.get("run", "") for s in job["steps"])
    assert all(not s.get("continue-on-error", False) for s in job["steps"])


def test_image_scan_cannot_be_skipped_before_publication_and_deploy_uses_scanned_digest():
    data = workflow()
    steps = data["jobs"]["build-candidate"]["steps"]
    build = next(
        i
        for i, s in enumerate(steps)
        if s.get("uses", "").startswith("docker/build-push-action@")
    )
    scan = next(
        i for i, s in enumerate(steps) if "security_scan.py image" in s.get("run", "")
    )
    export = next(i for i, s in enumerate(steps) if s.get("id") == "export")
    publisher = data["jobs"]["build"]["steps"]
    publish = next(i for i, s in enumerate(publisher) if s.get("id") == "publish")
    assert build < scan < export
    assert publisher[0]["name"] == "Require every verification and candidate gate"
    assert "if" not in steps[scan] and not steps[scan].get("continue-on-error", False)
    candidate = steps[build]["with"]["tags"]
    assert (
        candidate
        == steps[scan]["env"]["SCAN_IMAGE"]
        == publisher[publish]["env"]["CANDIDATE"]
    )
    assert "github.sha" in candidate
    assert "RepoDigests" in publisher[publish]["run"]
    deploy = data["jobs"]["deploy"]
    assert "github.event_name == 'push'" in deploy["if"]
    rollout = next(s for s in deploy["steps"] if "DEPLOY_IMAGE" in s.get("env", {}))
    assert data["jobs"]["build"]["outputs"] == {
        "digest": "${{ steps.publish.outputs.digest }}"
    }
    assert (
        rollout["env"]["DEPLOY_IMAGE"]
        == "ifeoluwashola/martsplaza-backend@${{ needs.build.outputs.digest }}"
    )
    assert "--wait --wait-timeout" in rollout["run"]
    assert "export MARTSPLAZA_IMAGE" in rollout["run"]
    assert "trap " in rollout["run"]
    assert "StrictHostKeyChecking=yes" in rollout["run"]
    assert "UserKnownHostsFile" in rollout["run"]
    assert "accept-new" not in rollout["run"]
    assert "ops/deploy/ec2-host-key.pub" in rollout["run"]
    assert data["concurrency"]["cancel-in-progress"] is False


def test_manual_runs_and_pull_requests_do_not_publish_or_deploy():
    data = workflow()
    assert "workflow_dispatch" in data.get("on", data.get(True))
    for step in data["jobs"]["build"]["steps"]:
        if "docker push" in step.get("run", ""):
            assert "github.event_name == 'push'" in step["if"]
    assert "github.event_name == 'push'" in data["jobs"]["deploy"]["if"]


def test_scan_artifacts_are_only_allowlisted_summaries():
    for name in ["build-candidate", "secret-scan"]:
        for step in workflow()["jobs"][name]["steps"]:
            if step.get("uses", "").startswith("actions/upload-artifact@"):
                if step.get("name") == "Retain the scanned image for this run only":
                    assert (
                        step["with"]["path"]
                        == "${{ runner.temp }}/backend-candidate.tar.gz"
                    )
                    assert step["with"]["retention-days"] == 1
                    assert "github.event_name == 'push'" in step["if"]
                    continue
                assert step["with"]["path"] in [
                    "secret-scan-summary.json",
                    "image-scan-summary.json",
                ]
                assert step["with"]["retention-days"] == 14


@pytest.mark.parametrize(
    "source", ["${{ secrets.KEY }}", "${{\n secrets['KEY'] }}", "${{secrets.KEY}}"]
)
def test_secret_context_detection_cannot_be_hidden_by_whitespace(source):
    assert github_secret({"steps": [{"env": {"KEY": source}}]})


def test_python_ephemeral_secret_generation_is_not_a_repository_secret_reference():
    assert not github_secret({"run": "import secrets; value=secrets.token_urlsafe(48)"})


def test_publication_emits_one_exact_digest_output_with_real_newlines(tmp_path):
    import os
    import subprocess

    image = "ifeoluwashola/martsplaza-backend@sha256:" + "a" * 64
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\ncase "$1" in\npush) exit 0;;\nimage) printf "%s\\n" "'
        + image
        + '";;\n*) exit 2;;\nesac\n'
    )
    docker.chmod(0o755)
    output, summary = tmp_path / "output", tmp_path / "summary"
    script = next(
        s["run"]
        for s in workflow()["jobs"]["build"]["steps"]
        if s.get("id") == "publish"
    )
    subprocess.run(
        ["bash", "-c", script],
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "PATH": str(tmp_path) + ":/usr/bin:/bin",
            "CANDIDATE": "ifeoluwashola/martsplaza-backend:integration-" + "a" * 40,
            "GITHUB_SHA": "a" * 40,
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
    )
    assert output.read_text().splitlines() == ["digest=" + image.split("@", 1)[1]]
    assert "ifeoluwashola" not in output.read_text()
    assert len(summary.read_text().splitlines()) == 2


@pytest.mark.parametrize(
    "image",
    [
        "",
        "ifeoluwashola/martsplaza-backend@",
        "ifeoluwashola/martsplaza-backend:integration",
    ],
)
def test_invalid_deployment_output_is_rejected_before_ssh(tmp_path, image):
    import os
    import subprocess

    marker = tmp_path / "network-called"
    for command in ("ssh", "scp"):
        executable = tmp_path / command
        executable.write_text('#!/bin/sh\ntouch "$NETWORK_MARKER"\nexit 99\n')
        executable.chmod(0o755)
    rollout = next(
        s["run"]
        for s in workflow()["jobs"]["deploy"]["steps"]
        if "DEPLOY_IMAGE" in s.get("env", {})
    )
    result = subprocess.run(
        ["bash", "-c", rollout],
        capture_output=True,
        env={
            **os.environ,
            "PATH": str(tmp_path) + ":/usr/bin:/bin",
            "DEPLOY_IMAGE": image,
            "NETWORK_MARKER": str(marker),
        },
    )
    assert result.returncode != 0
    assert not marker.exists()


def test_remote_digest_update_preserves_private_env_and_fails_atomically(
    tmp_path, monkeypatch
):
    import os
    import sys

    import pytest

    rollout = next(
        s["run"]
        for s in workflow()["jobs"]["deploy"]["steps"]
        if "DEPLOY_IMAGE" in s.get("env", {})
    )
    script = rollout.split("<<'PYENV'\n", 1)[1].split("\nPYENV", 1)[0]
    path = tmp_path / ".env.integration"
    initial = "# retained comment\nSECRET_KEY=private-synthetic-canary\nMARTSPLAZA_IMAGE=old-image\n"
    path.write_text(initial)
    path.chmod(0o600)
    image = "ifeoluwashola/martsplaza-backend@sha256:" + "a" * 64
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["-", image])
    replace = os.replace

    def unavailable(*args):
        raise OSError("Synthetic atomic replace failure")

    monkeypatch.setattr(os, "replace", unavailable)
    with pytest.raises(OSError):
        exec(compile(script, "<reviewed-deployment-env-update>", "exec"), {})
    assert path.read_text() == initial
    assert sorted(p.name for p in tmp_path.iterdir()) == [".env.integration"]
    monkeypatch.setattr(os, "replace", replace)
    exec(compile(script, "<reviewed-deployment-env-update>", "exec"), {})
    assert path.read_text() == initial.replace(
        "MARTSPLAZA_IMAGE=old-image", "MARTSPLAZA_IMAGE=" + image
    )
    assert path.stat().st_mode & 0o777 == 0o600


def test_service_health_commands_use_runner_supported_argument_quotes():
    services = workflow()["jobs"]["verify-shards"]["services"]
    assert set(services) >= {
        "postgres",
        "redis",
        "rabbitmq",
        "elasticsearch",
        "mailpit",
    }
    for service in services.values():
        options = service["options"]
        command = re.search(r'--health-cmd\s+("[^"]+"|\S+)', options)
        assert command and not command[1].startswith("'")
        assert "--health-timeout" in options and "--health-retries" in options
