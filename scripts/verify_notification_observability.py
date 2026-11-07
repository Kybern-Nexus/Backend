"""Local synthetic OTLP -> Prometheus rule -> Alertmanager -> bounded receiver.
No messages, financial effects or provider operations are generated.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=480)
    args = parser.parse_args()
    if not 360 <= args.timeout <= 900:
        raise ValueError(
            "Use a bounded interval covering the real five-minute alert threshold"
        )
    os.environ.update(isolated_environment(os.environ))
    from api.infrastructure import telemetry
    from api.infrastructure.settings import Settings

    settings = Settings(
        ENVIRONMENT="test",
        DB_NAME="backend_verify",
        TELEMETRY_ENABLED=True,
        OTEL_SERVICE_NAME="martsplaza-dispatcher",
        SERVICE_VERSION="e07-synthetic-probe",
        OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318",
        OTEL_EXPORTER_OTLP_HEADERS="",
        OTEL_METRIC_INTERVAL_SECONDS=5,
    )
    runtime = telemetry.Runtime(settings)
    started = time.monotonic()
    docker_env = dict(os.environ)
    for key in (
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_TLS",
        "DOCKER_TLS_VERIFY",
        "DOCKER_CERT_PATH",
    ):
        docker_env.pop(key, None)
    docker = ["docker", "--host=unix:///var/run/docker.sock"]

    def query(url):
        code = (
            "import urllib.request; print(urllib.request.urlopen("
            + repr(url)
            + ",timeout=5).read().decode())"
        )
        result = subprocess.run(
            docker + ["exec", "backend-observability-health-1", "python", "-c", code],
            check=False,
            env=docker_env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return json.loads(result.stdout) if result.returncode == 0 else None

    try:
        from api.infrastructure.notification_monitoring import BUCKETS

        runtime.notification_work = {key: (0, 0) for key in BUCKETS}
        runtime.notification_work["email", "uncertain"] = (1, 1000)
        runtime.notification_collection_ok = True
        while time.monotonic() - started < args.timeout:
            runtime.notification_updated_at = time.perf_counter()
            data = query("http://127.0.0.1:8080/alerts") or []
            if any(
                row["alertname"] == "NotificationOutcomeUncertain"
                and row["status"] == "firing"
                for row in data
            ):
                # Also require a firing rule in Prometheus, not a direct receiver injection.
                rules = query("http://prometheus:9090/api/v1/alerts")
                assert any(
                    row["labels"]["alertname"] == "NotificationOutcomeUncertain"
                    and row["state"] == "firing"
                    for row in rules["data"]["alerts"]
                )
                print(
                    "PASS: synthetic notification uncertainty reached Prometheus firing rule, Alertmanager and local receiver.",
                    flush=True,
                )
                return
            print(
                f"Waiting for the real notification alert threshold ({int(time.monotonic() - started)}s elapsed)",
                flush=True,
            )
            time.sleep(10)
        raise RuntimeError(
            "Notification alert pipeline did not reach its local receiver"
        )
    finally:
        runtime.notification_work = {key: (0, 0) for key in runtime.notification_work}
        runtime.notification_updated_at = time.perf_counter()
        runtime.metrics.force_flush()
        runtime.shutdown()


if __name__ == "__main__":
    main()
