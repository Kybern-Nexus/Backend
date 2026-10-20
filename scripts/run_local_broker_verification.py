"""Prepare only the isolated local broker vhost; never print generated credentials."""

import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
config = dotenv_values(ROOT / ".env.compose")
password = config.get("MP_BROKER_PASSWORD")
if not password:
    raise SystemExit("Initialize local Compose credentials and RabbitMQ first")
names = subprocess.check_output(
    ["docker", "exec", "backend-rabbitmq-1", "rabbitmqctl", "list_vhosts", "--silent"],
    text=True,
).splitlines()
if "martsplaza_verify" not in names:
    subprocess.run(
        [
            "docker",
            "exec",
            "backend-rabbitmq-1",
            "rabbitmqctl",
            "add_vhost",
            "martsplaza_verify",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
subprocess.run(
    [
        "docker",
        "exec",
        "backend-rabbitmq-1",
        "rabbitmqctl",
        "set_permissions",
        "-p",
        "martsplaza_verify",
        "martsplaza",
        ".*",
        ".*",
        ".*",
    ],
    check=True,
    stdout=subprocess.DEVNULL,
)
env = dict(os.environ)
env["TEST_BROKER_URL"] = (
    "amqp://martsplaza:"
    + quote(password, safe="")
    + "@127.0.0.1:5672/martsplaza_verify"
)
print("Prepared dedicated local verification vhost; credentials withheld.", flush=True)
raise SystemExit(
    subprocess.call(
        [sys.executable, str(ROOT / "scripts/run_verification.py"), "--broker"],
        cwd=ROOT,
        env=env,
    )
)
