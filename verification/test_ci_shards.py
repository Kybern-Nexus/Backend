"""CI partitions the complete suite without sharing databases between workers."""

from pathlib import Path

import pytest
import yaml

from scripts.run_verification import shard_targets, shard_cost


def test_every_verification_file_runs_exactly_once_across_ci_shards():
    root = Path("verification")
    expected = {str(p) for p in root.rglob("test_*.py")}
    shards = [shard_targets([str(root)], i, 8) for i in range(8)]
    flattened = [p for group in shards for p in group]
    assert set(flattened) == expected
    assert len(flattened) == len(set(flattened))
    loads = [sum(shard_cost(p) for p in group) for group in shards]
    assert max(loads) - min(loads) <= 3
    assert shards == [shard_targets([str(root)], i, 8) for i in range(8)]


@pytest.mark.parametrize("index,count", [(-1, 4), (4, 4), (0, 0), (0, 9)])
def test_bad_shard_cannot_silently_skip_tests(index, count):
    with pytest.raises(ValueError):
        shard_targets(["verification"], index, count)


def test_unsharded_local_command_keeps_existing_target_and_selection():
    assert shard_targets(["verification"], 0, 1) == ["verification"]
    assert shard_targets(["verification/test_ci_shards.py"], 0, 1) == [
        "verification/test_ci_shards.py"
    ]


def test_matrix_has_full_gate_isolation_and_fresh_os_security_layer():
    jobs = yaml.safe_load(
        Path(".github/workflows/deploy-integration.yaml").read_text()
    )["jobs"]
    verify = jobs["verify-shards"]
    assert verify["strategy"]["matrix"]["shard"] == list(range(8))
    assert verify["strategy"]["fail-fast"] is False
    assert "postgres" in verify["services"] and "redis" in verify["services"]
    assert any(
        "--shard-index ${{ matrix.shard }} --shard-count 8" in step.get("run", "")
        for step in verify["steps"]
    )
    uploads = [
        step
        for step in verify["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert all("${{ matrix.shard }}" in step["with"]["name"] for step in uploads)
    assert "verify" in jobs["build"]["needs"]
    gate = jobs["verify"]
    assert gate["needs"] == "verify-shards" and gate["if"] == "always()"
    check = gate["steps"][0]
    assert check["env"]["SHARDS_RESULT"] == "${{ needs.verify-shards.result }}"
    assert check["run"] == 'test "$SHARDS_RESULT" = success'
    image = next(
        step
        for step in jobs["build-candidate"]["steps"]
        if step.get("uses", "").startswith("docker/build-push-action@")
    )
    assert image["with"]["no-cache-filters"] == "base"
    assert (
        "SECURITY_PATCH_REVISION=${{ github.run_id }}-${{ github.run_attempt }}"
        in image["with"]["build-args"]
    )
    dockerfile = Path("Dockerfile").read_text()
    assert dockerfile.index("ARG SECURITY_PATCH_REVISION=local") < dockerfile.index(
        "apk upgrade"
    )
    assert 'test -n "$SECURITY_PATCH_REVISION"' in dockerfile
    assert image["with"]["cache-from"] == "type=gha"
    # Runtime patches cannot invalidate the independent, locked dependency stage.
    assert "FROM python-base AS base" in dockerfile
    assert "FROM python-base AS builder" in dockerfile
    assert "FROM base AS runtime" in dockerfile
    assert dockerfile.count("FROM python:") == 1
    assert "COPY --from=builder /app/venv /app/venv" in dockerfile
    assert "--require-hashes -r requirements.txt" in dockerfile
    assert "USER appuser" in dockerfile


def test_sharding_preserves_both_default_pytest_filename_patterns_and_nested_tests(
    tmp_path,
):
    nested = tmp_path / "nested"
    nested.mkdir()
    expected = [tmp_path / "test_first.py", nested / "second_test.py"]
    for p in expected + [nested / "helper.py"]:
        p.write_text("")
    actual = [p for i in range(2) for p in shard_targets([str(tmp_path)], i, 2)]
    assert set(actual) == {str(p) for p in expected}


def test_weighted_partition_separates_known_slow_fixture_files(tmp_path):
    files = [
        tmp_path / name
        for name in [
            "test_shipping_packing.py",
            "test_courier_pickup.py",
            "test_fast.py",
            "test_fast2.py",
        ]
    ]
    for path in files:
        path.write_text("")
    groups = [shard_targets([str(tmp_path)], i, 2) for i in range(2)]
    assert not any(
        str(files[0]) in group and str(files[1]) in group for group in groups
    )
    assert set(sum(groups, [])) == {str(path) for path in files}


def test_build_starts_in_parallel_but_publish_requires_all_checks_and_scanned_bytes():
    jobs = yaml.safe_load(
        Path(".github/workflows/deploy-integration.yaml").read_text()
    )["jobs"]
    assert "needs" not in jobs["build-candidate"]
    assert set(jobs["build"]["needs"]) == {
        "build-candidate",
        "verify",
        "security",
        "secret-scan",
    }
    assert jobs["build"]["if"] == "always()"
    assert jobs["build-candidate"].get("permissions", {"contents": "read"}) == {
        "contents": "read"
    }
    assert not any(
        "docker push" in step.get("run", "")
        for step in jobs["build-candidate"]["steps"]
    )
    assert not any(
        "REGISTRY_TOKEN" in str(step) for step in jobs["build-candidate"]["steps"]
    )
    restore = next(
        step
        for step in jobs["build"]["steps"]
        if step.get("name", "").startswith("Restore only")
    )
    assert 'gh run download "$GITHUB_RUN_ID"' in restore["run"]
    assert "sha256sum --check --status" in restore["run"]
    assert 'test "$actual" = "$EXPECTED_IMAGE_ID"' in restore["run"]
    assert "$GITHUB_RUN_ATTEMPT" in str(jobs["build-candidate"])
    assert (
        restore["env"]["CANDIDATE_ARTIFACT"]
        == "${{ needs.build-candidate.outputs.artifact_name }}"
    )
    for step in jobs["verify-shards"]["steps"]:
        if step.get("name") in {
            "Static security analysis",
            "Validate implementation tracker once",
            "Rehearse isolated database restore",
        }:
            assert step["if"] == "matrix.shard == 0"


@pytest.mark.parametrize(
    "gate", ["VERIFY_RESULT", "SECURITY_RESULT", "SECRETS_RESULT", "CANDIDATE_RESULT"]
)
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_any_failed_cancelled_or_skipped_gate_stops_publication(gate, result):
    import os
    import subprocess

    jobs = yaml.safe_load(
        Path(".github/workflows/deploy-integration.yaml").read_text()
    )["jobs"]
    script = jobs["build"]["steps"][0]["run"]
    env = {
        **os.environ,
        **{
            key: "success"
            for key in [
                "VERIFY_RESULT",
                "SECURITY_RESULT",
                "SECRETS_RESULT",
                "CANDIDATE_RESULT",
            ]
        },
        gate: result,
    }
    assert (
        subprocess.run(["bash", "-c", script], env=env, capture_output=True).returncode
        != 0
    )


@pytest.mark.parametrize("tamper", [None, "archive", "image", "other_run"])
def test_candidate_restore_rejects_changed_bytes_or_image_identity_before_publish(
    tmp_path, tamper
):
    import gzip
    import hashlib
    import os
    import subprocess

    jobs = yaml.safe_load(
        Path(".github/workflows/deploy-integration.yaml").read_text()
    )["jobs"]
    script = next(
        s["run"]
        for s in jobs["build"]["steps"]
        if s.get("name", "").startswith("Restore only")
    )
    archive = tmp_path / "fixture.tar.gz"
    archive.write_bytes(gzip.compress(b"the exact scanned image"))
    gh = tmp_path / "gh"
    gh.write_text(
        '#!/bin/sh\nmkdir -p "$RUNNER_TEMP/scanned-candidate"\ncp "$FIXTURE_ARCHIVE" "$RUNNER_TEMP/scanned-candidate/backend-candidate.tar.gz"\n'
    )
    gh.chmod(0o755)
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\ncase "$1" in\nload) cat > "$LOADED_IMAGE";;\nimage) printf "%s\\n" "$ACTUAL_IMAGE_ID";;\n*) exit 9;;\nesac\n'
    )
    docker.chmod(0o755)
    expected_id = "sha256:" + "a" * 64
    loaded = tmp_path / "loaded"
    result = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        env={
            **os.environ,
            "PATH": str(tmp_path) + ":/usr/bin:/bin",
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_RUN_ID": "123",
            "GITHUB_REPOSITORY": "Kybern-Nexus/Backend",
            "CANDIDATE_ARTIFACT": "backend-candidate-999-1"
            if tamper == "other_run"
            else "backend-candidate-123-1",
            "EXPECTED_ARCHIVE_SHA": "b" * 64
            if tamper == "archive"
            else hashlib.sha256(archive.read_bytes()).hexdigest(),
            "EXPECTED_IMAGE_ID": expected_id,
            "ACTUAL_IMAGE_ID": "sha256:" + "c" * 64
            if tamper == "image"
            else expected_id,
            "CANDIDATE": "candidate:synthetic",
            "FIXTURE_ARCHIVE": str(archive),
            "LOADED_IMAGE": str(loaded),
        },
    )
    assert (result.returncode == 0) is (tamper is None)
    if tamper in {"archive", "other_run"}:
        assert not loaded.exists()
    elif tamper is None:
        assert loaded.read_bytes() == b"the exact scanned image"
