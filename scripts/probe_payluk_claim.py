"""Measure Payluk's seller-claim lifecycle on newly created sandbox fixtures."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_claim_probe import (
    ClaimProbe,
    ProbeStopped,
    private_journal,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "prepare",
            "early",
            "eligible",
            "dispute",
            "observe",
            "report",
            "webhook",
        ],
    )
    parser.add_argument("--scenario", choices=["claim", "dispute"], default="claim")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--execute-sandbox-writes", action="store_true")
    parser.add_argument("--webhook-body", type=Path)
    parser.add_argument("--webhook-signature-file", type=Path)
    args = parser.parse_args()
    probe, db = None, None
    try:
        if (
            args.action in {"prepare", "early", "eligible", "dispute"}
            and not args.execute_sandbox_writes
        ):
            raise ValueError("Explicit sandbox-write flag required")
        values = dict(os.environ)
        if args.env_file:
            if args.env_file.is_symlink() or args.env_file.stat().st_mode & 0o077:
                raise ValueError("Private configuration required")
            for line in args.env_file.read_text().splitlines():
                if line.strip() and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
        config = StagingConfig.from_mapping(values)
        db = private_journal(
            args.state_file
            or Path("var/private/payluk") / (args.scenario + "-probe.sqlite3")
        )
        probe = ClaimProbe(config, db, scenario=args.scenario)
        if args.action == "prepare":
            result = probe.prepare()
        elif args.action in {"early", "eligible"}:
            result = probe.claim(args.action)
        elif args.action == "observe":
            result = probe.observe()
        elif args.action == "dispute":
            result = probe.dispute()
        elif args.action == "webhook":
            if not args.webhook_body or not args.webhook_signature_file:
                raise ValueError("Body and signature files required")
            for path in (args.webhook_body, args.webhook_signature_file):
                if path.is_symlink() or path.stat().st_mode & 0o077:
                    raise ValueError("Private webhook files required")
            probe.ingest_webhook(
                args.webhook_body.read_bytes(),
                args.webhook_signature_file.read_text().strip(),
            )
            result = probe.report()
        else:
            result = probe.report()
        print(json.dumps(result, indent=2))
        return 0
    except ProbeStopped as error:
        result = probe.report() if probe else {"environment": "test"}
        result["probe_state"] = str(error)
        print(json.dumps(result, indent=2))
        return 1
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
        print(
            json.dumps(
                {
                    "environment": "test",
                    "probe_state": "private_configuration_or_evidence_invalid",
                }
            )
        )
        return 2
    finally:
        if probe:
            probe.close()
        if db:
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
