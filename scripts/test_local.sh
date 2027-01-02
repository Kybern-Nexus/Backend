#!/usr/bin/env bash
set -euo pipefail

# Run MartsPlaza Backend verification tests locally against the isolated
# `backend_verify` Postgres database and Redis DB 15 (never touches dev/prod).
#
# Usage:
#   ./scripts/test_local.sh verification/test_selective_checkout.py
#   ./scripts/test_local.sh verification/test_selective_checkout.py -k test_unknown
#   ./scripts/test_local.sh --all
#   ./scripts/test_local.sh --broker
#   ./scripts/test_local.sh --ruff

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "ERROR: ${PYTHON} not found."
  echo "Create it once with:"
  echo "  cd ${ROOT_DIR} && python3 -m venv .venv && .venv/bin/pip install --no-compile --require-hashes -r requirements-dev.txt"
  exit 1
fi

export TEST_DB_HOST="${TEST_DB_HOST:-127.0.0.1}"
export TEST_DB_PORT="${TEST_DB_PORT:-5432}"
export TEST_DB_USER="${TEST_DB_USER:-backend}"
export TEST_DB_PASSWORD="${TEST_DB_PASSWORD:-backend_local}"
export TEST_REDIS_URL="${TEST_REDIS_URL:-redis://127.0.0.1:6379/15}"

if [[ "${1:-}" == "--ruff" ]]; then
  exec "${ROOT_DIR}/.venv/bin/ruff" check --config ruff-security.toml api main.py
fi

# Always apply pending Alembic migrations to the isolated backend_verify DB first.
"$PYTHON" - <<'PYMIGRATE'
import os, subprocess, sys
from verification.isolation import isolated_environment

env = dict(os.environ)
env.update(isolated_environment(env))
rc = subprocess.call([sys.executable, "-m", "alembic", "upgrade", "head"], env=env)
if rc != 0:
    print(
        "\nFailed to migrate isolated `backend_verify` database.\n"
        "Make sure PostgreSQL is running and the role/db exist:\n"
        "  psql postgres -c \"CREATE ROLE backend WITH LOGIN PASSWORD 'backend_local';\"\n"
        "  psql postgres -c \"CREATE DATABASE backend_verify OWNER backend;\"\n",
        file=sys.stderr,
    )
    sys.exit(rc)
PYMIGRATE

if [[ "${1:-}" == "--all" ]]; then
  shift
  exec "$PYTHON" scripts/run_verification.py --integration "$@"
fi

if [[ "${1:-}" == "--broker" ]]; then
  shift
  export TEST_BROKER_URL="${TEST_BROKER_URL:-amqp://verify:ci_only@127.0.0.1:5672/martsplaza_verify}"
  exec "$PYTHON" scripts/run_verification.py --broker "$@"
fi

if [[ $# -eq 0 ]]; then
  echo "Usage: $0 <pytest-target...> | --all | --broker | --ruff"
  exit 2
fi

exec "$PYTHON" - "$@" <<'PYRUN'
import os, subprocess, sys
from uuid import uuid4
from verification.isolation import isolated_environment

env = dict(os.environ)
env.update(isolated_environment(env))
env["MARTSPLAZA_INTEGRATION_TESTS"] = "1"
env["MARTSPLAZA_BROKER_TESTS"] = "0"
suffix = uuid4().hex
env.update(
    TASK_QUEUE="verify.tasks." + suffix,
    DEAD_LETTER_QUEUE="verify.dead." + suffix,
    TASK_EXCHANGE="verify.tasks",
    DEAD_LETTER_EXCHANGE="verify.dead",
)
sys.exit(subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], env=env))
PYRUN
