"""Exercise the actual pinned secret scanner with disposable, never-issued tokens."""

import argparse
import contextlib
import io
import secrets
import subprocess
import tempfile
from pathlib import Path

from security_scan import ScanError, scan_secrets


def git(repo, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Security canary",
            "-c",
            "user.email=security-canary@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=30,
    )


def verify(tool):
    with tempfile.TemporaryDirectory(prefix="martsplaza-security-canary-") as folder:
        repo = Path(folder)
        git(repo, "init", "--initial-branch=main")
        (repo / "README.md").write_text("Disposable scanner control.\n")
        git(repo, "add", "README.md")
        git(repo, "commit", "-m", "Clean control")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            assert scan_secrets(tool, repo) == 0
            # This random string has never been issued by a provider and is never used.
            canary = "ghp_" + secrets.token_hex(18)
            (repo / "canary.txt").write_text('token = "' + canary + '"\n')
            git(repo, "add", "canary.txt")
            git(repo, "commit", "-m", "Synthetic scanner control")
            assert scan_secrets(tool, repo) == 1
            git(repo, "rm", "canary.txt")
            git(repo, "commit", "-m", "Remove synthetic control from tip")
            assert scan_secrets(tool, repo) == 1
        assert canary not in output.getvalue()
    print(
        "Secret scanner canary passed: clean, blocked and removed-from-tip history controls; no token output"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", required=True)
    args = parser.parse_args()
    try:
        verify(args.tool)
    except (AssertionError, ScanError, OSError, subprocess.SubprocessError):
        raise SystemExit(
            "Security canary failed; scanner gate must remain blocked"
        ) from None


if __name__ == "__main__":
    main()
