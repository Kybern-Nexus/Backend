"""CI partitions the complete suite without sharing databases between workers."""

from pathlib import Path

import pytest
import yaml

from scripts.run_verification import shard_targets


def test_every_verification_file_runs_exactly_once_across_ci_shards():
    root = Path("verification")
    expected = {str(p) for p in root.rglob("test_*.py")}
    shards = [shard_targets([str(root)], i, 4) for i in range(4)]
    flattened = [p for group in shards for p in group]
    assert set(flattened) == expected
    assert len(flattened) == len(set(flattened))
    assert max(map(len, shards)) - min(map(len, shards)) <= 1
    assert shards == [shard_targets([str(root)], i, 4) for i in range(4)]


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
    assert verify["strategy"]["matrix"]["shard"] == list(range(4))
    assert verify["strategy"]["fail-fast"] is False
    assert "postgres" in verify["services"] and "redis" in verify["services"]
    assert any(
        "--shard-index ${{ matrix.shard }} --shard-count 4" in step.get("run", "")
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
        for step in jobs["build"]["steps"]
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
