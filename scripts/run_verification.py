"""Run tests with explicit, isolated service targets. Does not create/drop databases."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment

PAYLUK_LIFECYCLE = [
    "test_payluk_sandbox.py",
    "test_payluk_order_bindings.py",
    "test_payluk_sessions.py",
    "test_payluk_escrows.py",
    "test_payluk_capture_workflow.py",
    "test_payluk_application.py",
    "test_payluk_payment_races.py",
    "test_payluk_webhooks.py",
    "test_payluk_settlement_poll.py",
    "test_payluk_monitoring.py",
    "test_buyer_wallet_workflow.py",
    "test_refund_buyer_fee.py",
    "test_store_credit.py",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--integration", action="store_true")
    parser.add_argument("--broker", action="store_true")
    parser.add_argument("--suite", choices=("all", "payluk-lifecycle"), default="all")
    args = parser.parse_args()
    if args.suite == "payluk-lifecycle" and not args.integration:
        parser.error("payluk-lifecycle requires --integration and isolated test services")
    env = dict(os.environ)
    env.update(isolated_environment(env))
    env["MARTSPLAZA_INTEGRATION_TESTS"] = (
        "1" if args.integration or args.broker else "0"
    )
    env["MARTSPLAZA_BROKER_TESTS"] = "1" if args.broker else "0"
    suffix = uuid4().hex
    env.update(
        TASK_QUEUE="verify.tasks." + suffix,
        DEAD_LETTER_QUEUE="verify.dead." + suffix,
        TASK_EXCHANGE="verify.tasks",
        DEAD_LETTER_EXCHANGE="verify.dead",
    )
    if args.broker and not env.get("BROKER_URL"):
        raise RuntimeError("--broker requires an isolated TEST_BROKER_URL")
    targets = (
        [str(ROOT / "verification" / name) for name in PAYLUK_LIFECYCLE]
        if args.suite == "payluk-lifecycle"
        else ["verification"]
    )
    return subprocess.call(
        [sys.executable, "-m", "pytest", *targets, "-q", "--tb=short"],
        cwd=ROOT,
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
