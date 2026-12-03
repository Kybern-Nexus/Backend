"""Fail-closed scanner boundaries and safe report projection; no live credentials."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from scripts import security_scan as scans


def image_report(severity=None):
    return {
        "SchemaVersion": 2,
        "ArtifactType": "container_image",
        "Metadata": {"OS": {"EOSL": False}, "PRIVATE": "private-config-canary"},
        "Results": [
            {
                "Vulnerabilities": []
                if severity is None
                else [
                    {
                        "Severity": severity,
                        "Description": "private-description-canary",
                        "FixedVersion": "",
                    }
                ]
            }
        ],
    }


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL", "UNKNOWN"])
def test_image_policy_blocks_unfixed_high_critical_and_unknown(severity):
    result = scans.image_summary(image_report(severity))
    assert result["status"] == "blocked"
    assert result["severities"][severity] == 1
    assert "private-" not in json.dumps(result)


@pytest.mark.parametrize("severity", [None, "LOW", "MEDIUM"])
def test_complete_image_report_keeps_nonblocking_counts(severity):
    result = scans.image_summary(image_report(severity))
    assert result["status"] == "clean"
    if severity:
        assert result["severities"][severity] == 1


def test_end_of_life_base_is_blocked_even_without_reported_cves():
    data = image_report()
    data["Metadata"]["OS"]["EOSL"] = True
    assert scans.image_summary(data)["status"] == "blocked"


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"SchemaVersion": 1},
        {"SchemaVersion": 2, "ArtifactType": "container_image", "Results": []},
        {"SchemaVersion": 2, "ArtifactType": "container_image", "Results": ["invalid"]},
        image_report("UNCLASSIFIED"),
    ],
)
def test_incomplete_or_unclassified_image_results_cannot_pass(data):
    with pytest.raises(scans.ScanError):
        scans.image_summary(data)


def test_secret_report_never_exports_matches_paths_secrets_or_other_fields(
    tmp_path, capsys
):
    canary = "private-field-canary"
    result = scans.secret_summary(
        [
            {
                "RuleID": "generic-api-key",
                "Secret": canary,
                "Match": canary,
                "File": canary,
                "Commit": canary,
            }
        ]
    )
    assert result["status"] == "blocked" and result["findings"] == 1
    path = tmp_path / "safe.json"
    assert scans.emit(result, path) == 1
    assert canary not in path.read_text() + capsys.readouterr().out


@pytest.mark.parametrize(
    "data", [None, {}, ["not-a-finding"], [{"RuleID": "bad\nvalue"}]]
)
def test_malformed_secret_report_cannot_pass(data):
    with pytest.raises(scans.ScanError):
        scans.secret_summary(data)


def test_modified_scanner_binary_is_rejected_without_echoing_path(
    tmp_path, monkeypatch
):
    binary = tmp_path / "private-input-canary"
    binary.write_bytes(b"changed tool")
    monkeypatch.setattr(
        scans,
        "lock_for",
        lambda name: {"binary_sha256": hashlib.sha256(b"original").hexdigest()},
    )
    with pytest.raises(scans.ScanError) as error:
        scans.verified_tool("gitleaks", binary)
    assert "private-input-canary" not in str(error.value)


@pytest.mark.parametrize(
    "raw,code", [(None, 0), ("not JSON private-canary", 0), ("[]", 2), ("[]", 10)]
)
def test_secret_transport_errors_and_inconsistent_status_fail_without_details(
    tmp_path, monkeypatch, capsys, raw, code
):
    monkeypatch.setattr(scans, "verified_tool", lambda *args: "/synthetic/tool")
    monkeypatch.setattr(
        scans.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=b"false\n"),
    )

    def run(command, scratch, **kwargs):
        if raw is not None:
            (scratch / "report.json").write_text(raw)
        return code

    monkeypatch.setattr(scans, "run_private", run)
    monkeypatch.setattr(
        "sys.argv",
        [
            "security_scan.py",
            "secrets",
            "--tool",
            "/private-canary",
            "--repo",
            str(tmp_path),
        ],
    )
    assert scans.main() == 2
    output = capsys.readouterr()
    assert "private-canary" not in output.out + output.err


def test_shallow_checkout_is_never_a_clean_full_history_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(scans, "verified_tool", lambda *args: "/synthetic/tool")
    monkeypatch.setattr(
        scans.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=b"true\n"),
    )
    with pytest.raises(scans.ScanError):
        scans.scan_secrets("/tool", tmp_path)


def test_image_transport_forces_full_scan_and_discards_environment_bypasses(
    monkeypatch,
):
    monkeypatch.setattr(scans, "verified_tool", lambda *args: "/synthetic/tool")
    monkeypatch.setenv("TRIVY_SKIP_DB_UPDATE", "true")
    monkeypatch.setenv("TRIVY_IGNORE_UNFIXED", "true")

    def run(command, scratch, *, env):
        assert not any(k.startswith("TRIVY_") for k in env)
        assert "--ignore-unfixed=false" in command
        assert command[command.index("--scanners") + 1] == "vuln"
        assert json.loads((scratch / "trivy.yaml").read_text()) == {}
        assert (scratch / "ignore").read_text() == ""
        (scratch / "report.json").write_text(json.dumps(image_report("HIGH")))
        return 0

    monkeypatch.setattr(scans, "run_private", run)
    assert scans.scan_image("/tool", "synthetic:test") == 1


def test_installer_checks_both_archive_and_binary_hashes_before_writing(
    tmp_path, monkeypatch
):
    import io
    import tarfile

    payload = b"synthetic scanner bytes"
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as bundle:
        member = tarfile.TarInfo("gitleaks")
        member.size = len(payload)
        bundle.addfile(member, io.BytesIO(payload))
    data = archive.getvalue()
    locked = {
        "version": "synthetic",
        "url": "https://github.com/owner/repo/synthetic",
        "archive_sha256": hashlib.sha256(data).hexdigest(),
        "binary_sha256": hashlib.sha256(payload).hexdigest(),
    }
    monkeypatch.setattr(scans, "lock_for", lambda _: locked)
    monkeypatch.setattr(scans.platform, "system", lambda: "Linux")
    monkeypatch.setattr(scans.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        scans.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(data)
    )
    scans.install("gitleaks", tmp_path / "good")
    assert (tmp_path / "good/gitleaks").read_bytes() == payload
    locked["archive_sha256"] = "0" * 64
    with pytest.raises(scans.ScanError):
        scans.install("gitleaks", tmp_path / "bad-archive")
    assert not (tmp_path / "bad-archive/gitleaks").exists()
    locked["archive_sha256"] = hashlib.sha256(data).hexdigest()
    locked["binary_sha256"] = "0" * 64
    with pytest.raises(scans.ScanError):
        scans.install("gitleaks", tmp_path / "bad-binary")
    assert not (tmp_path / "bad-binary/gitleaks").exists()


def test_image_diagnostics_include_public_fix_coordinates_without_raw_fields():
    report = image_report("HIGH")
    finding = report["Results"][0]["Vulnerabilities"][0]
    finding.update(
        VulnerabilityID="CVE-2026-12345",
        PkgName="libssl3",
        InstalledVersion="3.6.0-r0",
        FixedVersion="3.6.1-r0",
        PkgPath="/private/path",
        Title="private-title-canary",
    )
    summary = scans.image_summary(report)
    assert summary["status"] == "blocked"
    assert summary["packages"] == [
        {
            "id": "CVE-2026-12345",
            "package": "libssl3",
            "installed": "3.6.0-r0",
            "fixed": "3.6.1-r0",
            "severity": "HIGH",
        }
    ]
    assert "private-" not in json.dumps(summary)


def test_malformed_diagnostic_coordinates_cannot_export_arbitrary_content_or_clear_scan():
    report = image_report("HIGH")
    report["Results"][0]["Vulnerabilities"][0].update(
        VulnerabilityID="private-secret-canary", PkgName="/private/path"
    )
    summary = scans.image_summary(report)
    assert summary["packages"] == [] and summary["status"] == "blocked"
