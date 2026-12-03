"""Pinned CI scanners with private scratch data and allowlisted public summaries."""

import argparse
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("security-tools.json")
SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}


class ScanError(Exception):
    """Only fixed messages may leave a scanner boundary."""


def lock_for(name):
    data = json.loads(LOCK.read_text())[name]
    if not all(
        re.fullmatch(r"[0-9a-f]{64}", data[k])
        for k in ["archive_sha256", "binary_sha256"]
    ):
        raise ScanError("Invalid scanner lock")
    return data


def verified_tool(name, path):
    if (
        hashlib.sha256(Path(path).read_bytes()).hexdigest()
        != lock_for(name)["binary_sha256"]
    ):
        raise ScanError("Scanner binary checksum mismatch")
    return str(Path(path).resolve())


def install(name, directory):
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "amd64"}:
        raise ScanError("CI scanner installer requires Linux amd64")
    locked = lock_for(name)
    if not locked["url"].startswith("https://github.com/"):
        raise ScanError("Invalid scanner download URL")
    request = urllib.request.Request(
        locked["url"], headers={"User-Agent": "MartsPlaza-CI"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        archive = response.read(150 * 1024 * 1024 + 1)
    if hashlib.sha256(archive).hexdigest() != locked["archive_sha256"]:
        raise ScanError("Scanner archive checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        member = bundle.getmember(name)
        if not member.isfile():
            raise ScanError("Invalid scanner archive")
        binary = bundle.extractfile(member).read()
    if hashlib.sha256(binary).hexdigest() != locked["binary_sha256"]:
        raise ScanError("Scanner binary checksum mismatch")
    target = Path(directory) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(binary)
    target.chmod(0o755)
    print(f"Verified {name} {locked['version']}")


def run_private(command, scratch, *, env=None, timeout=360):
    # Do not echo scanner output, exceptions, URLs, report contents or subprocess args.
    with (scratch / "scanner.log").open("wb") as output:
        return subprocess.run(
            command,
            stdout=output,
            stderr=subprocess.STDOUT,
            cwd=scratch,
            env=env,
            timeout=timeout,
            check=False,
        ).returncode


def secret_summary(data):
    if not isinstance(data, list):
        raise ScanError("Invalid secret scanner report")
    rules = Counter()
    for finding in data:
        if not isinstance(finding, dict) or not re.fullmatch(
            r"[a-z0-9-]{1,100}", finding.get("RuleID", "")
        ):
            raise ScanError("Invalid secret scanner report")
        rules[finding["RuleID"]] += 1
    return {
        "scanner": "gitleaks",
        "scope": "all reachable Git history",
        "findings": len(data),
        "rules": dict(rules),
        "status": "blocked" if data else "clean",
    }


def image_summary(data):
    if (
        not isinstance(data, dict)
        or data.get("SchemaVersion") != 2
        or data.get("ArtifactType") != "container_image"
        or not isinstance(data.get("Results"), list)
        or not data["Results"]
    ):
        raise ScanError("Invalid image scanner report")
    counts = Counter()
    packages = []
    for result in data["Results"]:
        if not isinstance(result, dict):
            raise ScanError("Invalid image scanner report")
        findings = result.get("Vulnerabilities") or []
        if not isinstance(findings, list):
            raise ScanError("Invalid image scanner report")
        for finding in findings:
            if (
                not isinstance(finding, dict)
                or finding.get("Severity") not in SEVERITIES
            ):
                raise ScanError("Invalid image scanner report")
            counts[finding["Severity"]] += 1
            # Actionable public package coordinates only; never raw descriptions,
            # filesystem paths, image configuration, URLs or environment values.
            coordinates = {
                "id": finding.get("VulnerabilityID", ""),
                "package": finding.get("PkgName", ""),
                "installed": finding.get("InstalledVersion", ""),
                "fixed": finding.get("FixedVersion", ""),
            }
            if (
                re.fullmatch(
                    r"(?:CVE-[0-9]{4}-[0-9]{4,}|GHSA-[a-z0-9-]{10,40})",
                    coordinates["id"],
                )
                and re.fullmatch(
                    r"(?:[A-Za-z0-9][A-Za-z0-9_.+-]{0,119}|@[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)",
                    coordinates["package"],
                )
                and all(
                    isinstance(coordinates[k], str)
                    and re.fullmatch(r"[A-Za-z0-9.+:~,_ -]{0,160}", coordinates[k])
                    for k in ("installed", "fixed")
                )
            ):
                packages.append({**coordinates, "severity": finding["Severity"]})
    os_data = data.get("Metadata", {}).get("OS") or {}
    eosl = os_data.get("EOSL", False)
    if not isinstance(eosl, bool):
        raise ScanError("Invalid image scanner report")
    blocked = eosl or any(counts[s] for s in ["HIGH", "CRITICAL", "UNKNOWN"])
    return {
        "scanner": "trivy",
        "scope": "container image vulnerabilities",
        "severities": dict(counts),
        "packages": packages,
        "end_of_life_os": eosl,
        "status": "blocked" if blocked else "clean",
    }


def emit(summary, report):
    # Never copy raw scanner fields, matches, secrets, image configuration or logs.
    text = json.dumps(summary, indent=2) + "\n"
    if report:
        path = Path(report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print(text, end="")
    return 1 if summary["status"] == "blocked" else 0


def scan_secrets(tool, repo, report=None):
    tool = verified_tool("gitleaks", tool)
    repo = Path(repo).resolve()
    check = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--is-shallow-repository"],
        capture_output=True,
        check=False,
    )
    if check.returncode or check.stdout.strip() != b"false":
        raise ScanError("Secret scanning requires a complete Git checkout")
    with tempfile.TemporaryDirectory(prefix="martsplaza-secrets-") as folder:
        scratch = Path(folder)
        config = scratch / "gitleaks.toml"
        config.write_text("[extend]\nuseDefault = true\n")
        raw = scratch / "report.json"
        command = [
            tool,
            "git",
            "--config=" + str(config),
            "--log-opts=--all --full-history",
            "--ignore-gitleaks-allow",
            "--gitleaks-ignore-path=" + str(repo / ".gitleaksignore"),
            "--redact=100",
            "--no-banner",
            "--report-format=json",
            "--report-path=" + str(raw),
            "--timeout=180",
            "--exit-code=10",
            str(repo),
        ]
        code = run_private(command, scratch, timeout=210)
        if code not in {0, 10} or not raw.is_file():
            raise ScanError("Secret scanner failed; no clearance")
        summary = secret_summary(json.loads(raw.read_text()))
        if (code == 10) != bool(summary["findings"]):
            raise ScanError("Inconsistent secret scanner result")
    return emit(summary, report)


def scan_image(tool, image, report=None, cache=None):
    tool = verified_tool("trivy", tool)
    if not re.fullmatch(r"[a-z0-9][a-z0-9./:@_-]{0,500}", image):
        raise ScanError("Invalid image reference")
    with tempfile.TemporaryDirectory(prefix="martsplaza-image-") as folder:
        scratch = Path(folder)
        config, ignore, raw = (
            scratch / "trivy.yaml",
            scratch / "ignore",
            scratch / "report.json",
        )
        config.write_text("{}\n")
        ignore.write_text("")
        command = [
            tool,
            "image",
            "--config",
            str(config),
            "--ignorefile",
            str(ignore),
            "--scanners",
            "vuln",
            "--ignore-unfixed=false",
            "--severity",
            ",".join(sorted(SEVERITIES)),
            "--exit-code=0",
            "--format=json",
            "--list-all-pkgs=false",
            "--output",
            str(raw),
            "--timeout=5m",
        ]
        if cache:
            command += ["--cache-dir", str(Path(cache).resolve())]
        command.append(image)
        # Keep platform proxy/CA/Docker identity; disallow inherited scan bypass options.
        env = {k: v for k, v in os.environ.items() if not k.startswith("TRIVY_")}
        if run_private(command, scratch, env=env) != 0 or not raw.is_file():
            raise ScanError("Image scanner failed; no clearance")
        summary = image_summary(json.loads(raw.read_text()))
    return emit(summary, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("install")
    setup.add_argument("tool", choices=["gitleaks", "trivy"])
    setup.add_argument("--directory", required=True)
    secrets = commands.add_parser("secrets")
    secrets.add_argument("--repo", default=str(ROOT))
    image = commands.add_parser("image")
    image.add_argument("--image", required=True)
    image.add_argument("--cache-dir")
    for command in [secrets, image]:
        command.add_argument("--tool", required=True)
        command.add_argument("--report")
    args = parser.parse_args()
    try:
        if args.command == "install":
            install(args.tool, args.directory)
            return 0
        if args.command == "secrets":
            return scan_secrets(args.tool, args.repo, args.report)
        return scan_image(args.tool, args.image, args.report, args.cache_dir)
    except (
        ScanError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
        tarfile.TarError,
    ):
        # This includes URL/parser/process failures whose native messages can expose input.
        print(
            "Security scan failed; no clearance. Check configuration and tool availability.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
