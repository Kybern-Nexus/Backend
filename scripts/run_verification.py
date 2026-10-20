"""Run tests with explicit, isolated service targets. Does not create/drop databases."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--integration", action="store_true")
    parser.add_argument("--broker", action="store_true")
    args = parser.parse_args()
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
    return subprocess.call(
        [sys.executable, "-m", "pytest", "verification", "-q", "--tb=short"],
        cwd=ROOT,
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
