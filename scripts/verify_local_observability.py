"""Synthetic API → PostgreSQL → RabbitMQ → worker → OTLP smoke.

Uses backend_verify, dedicated verification vhost/queues and generated local broker
credentials. No public diagnostic endpoint or real provider operation is introduced.
--collector-outage briefly stops only this development Collector and restores it.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlencode
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def until(check, timeout=35):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError("Synthetic observability check exceeded its deadline")


def private_get(url):
    code = (
        "import urllib.request; print(urllib.request.urlopen("
        + repr(url)
        + ",timeout=5).read().decode())"
    )
    result = subprocess.run(
        ["docker", "exec", "backend-observability-health-1", "python", "-c", code],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=8,
    )
    return json.loads(result.stdout) if result.returncode == 0 else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--collector-outage", action="store_true")
    args = parser.parse_args()
    from dotenv import dotenv_values
    from verification.isolation import isolated_environment

    local = dotenv_values(ROOT / ".env.compose")
    password = local.get("MP_BROKER_PASSWORD")
    if not password:
        raise RuntimeError("Initialize the local Compose broker first")
    env = dict(os.environ)
    env["TEST_BROKER_URL"] = (
        "amqp://martsplaza:"
        + quote(password, safe="")
        + "@127.0.0.1:5672/martsplaza_verify"
    )
    env.update(isolated_environment(env))
    suffix = uuid4().hex
    env.update(
        TELEMETRY_ENABLED="true",
        OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318",
        OTEL_TRACE_SAMPLE_RATIO="1",
        OTEL_METRIC_INTERVAL_SECONDS="5",
        TASK_QUEUE="verify.tasks." + suffix,
        DEAD_LETTER_QUEUE="verify.dead." + suffix,
        TASK_EXCHANGE="verify.tasks",
        DEAD_LETTER_EXCHANGE="verify.dead",
    )
    os.environ.update(env)
    from main import app as registered_domain_models  # noqa: F401
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import delete
    from api.infrastructure import telemetry
    from api.infrastructure.diagnostics import DiagnosticMiddleware
    from api.infrastructure.worker import app, settings
    from api.infrastructure.jobs.service import enqueue, publish_due
    from api.infrastructure.jobs.broker import ConfirmedPublisher
    from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt
    from api.v1.database.db import SessionLocal
    from kombu import Queue

    telemetry.configure(settings)
    synthetic = FastAPI()
    synthetic.add_middleware(DiagnosticMiddleware)
    ids, traces = [], []

    @synthetic.post("/synthetic/commands/{command_id}")
    def command(command_id: str):
        ident = uuid4()
        with SessionLocal.begin() as db:
            event = enqueue(db, "system.health", {}, event_id=ident)
            traces.append(event.traceparent.split("-")[1])
        ids.append(ident)
        return {"accepted": True}

    worker_env = dict(env, OTEL_SERVICE_NAME="martsplaza-worker")
    hostname = "obs-" + suffix + "@local"
    log = tempfile.TemporaryFile()
    worker = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "api.infrastructure.worker:app",
            "worker",
            "--pool=solo",
            "--concurrency=1",
            "--queues=" + settings.TASK_QUEUE,
            "--hostname=" + hostname,
            "--loglevel=INFO",
            "--without-gossip",
            "--without-mingle",
        ],
        env=worker_env,
        stdout=log,
        stderr=log,
    )
    collector_stopped = False
    try:
        until(lambda: app.control.ping(destination=[hostname], timeout=0.5))

        def run_command():
            started = time.monotonic()
            response = TestClient(synthetic).post(
                "/synthetic/commands/PRIVATE_CANARY_987?token=PRIVATE_CANARY_987",
                headers={
                    "cookie": "PRIVATE_CANARY_987",
                    "authorization": "PRIVATE_CANARY_987",
                },
            )
            assert response.status_code == 200
            publish_due(SessionLocal, ConfirmedPublisher(app, settings), limit=1)

            def complete():
                with SessionLocal() as db:
                    event = db.get(OutboxEvent, ids[-1])
                    return (
                        event.status == "completed"
                        and db.get(InboxReceipt, ids[-1]) is not None
                    )

            until(complete)
            assert time.monotonic() - started < 10
            return traces[-1]

        trace_id = run_command()
        telemetry._runtime.traces.force_flush()
        telemetry._runtime.logs.force_flush()
        telemetry._runtime.metrics.force_flush()

        def stored_trace():
            data = private_get("http://tempo:3200/api/traces/" + trace_id)
            if data and all(
                '"' + name + '"' in json.dumps(data)
                for name in ["http.request", "outbox.publish", "work.consume"]
            ):
                return data

        data = until(stored_trace)

        def find_spans(value):
            if isinstance(value, dict):
                if value.get("name") in {
                    "http.request",
                    "outbox.publish",
                    "work.consume",
                }:
                    yield value
                for child in value.values():
                    yield from find_spans(child)
            elif isinstance(value, list):
                for child in value:
                    yield from find_spans(child)

        nodes = {node["name"]: node for node in find_spans(data)}
        assert (
            nodes["outbox.publish"]["parentSpanId"] == nodes["http.request"]["spanId"]
        )
        assert (
            nodes["work.consume"]["parentSpanId"] == nodes["outbox.publish"]["spanId"]
        )
        assert "PRIVATE_CANARY_987" not in json.dumps(data)
        query = '{service_name=~"martsplaza-.+"} | trace_id="' + trace_id + '"'

        def stored_logs():
            data = private_get(
                "http://loki:3100/loki/api/v1/query_range?"
                + urlencode({"query": query, "limit": 100})
            )
            return data if data and data.get("data", {}).get("result") else None

        logs = until(stored_logs)
        assert "PRIVATE_CANARY_987" not in json.dumps(logs)

        def stored_metrics():
            data = private_get(
                "http://prometheus:9090/api/v1/query?"
                + urlencode(
                    {
                        "query": 'martsplaza_operations_total{operation="work.consume",outcome="completed"}'
                    }
                )
            )
            return data if data and data.get("data", {}).get("result") else None

        until(stored_metrics)
        print(
            "PASS: API/outbox/broker/worker trace in Tempo; correlated logs in Loki; bounded metrics in Prometheus; private canaries absent.",
            flush=True,
        )
        if args.collector_outage:
            subprocess.run(
                ["docker", "stop", "backend-collector-1"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            collector_stopped = True
            run_command()
            # Force actual SDK network export while the Collector is unavailable.
            telemetry._runtime.traces.force_flush()
            telemetry._runtime.logs.force_flush()
            with SessionLocal() as db:
                assert db.get(InboxReceipt, ids[-1]) is not None
            print(
                "PASS: real Collector outage preserved committed command, outbox and worker receipt.",
                flush=True,
            )
    finally:
        if collector_stopped:
            subprocess.run(
                ["docker", "start", "backend-collector-1"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        worker.terminate()
        try:
            worker.wait(timeout=12)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)
        log.close()
        telemetry.shutdown()
        with SessionLocal.begin() as db:
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(ids)))
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(ids)))
        with app.connection_for_write() as connection:
            for name in [settings.TASK_QUEUE, settings.DEAD_LETTER_QUEUE]:
                Queue(name, channel=connection.default_channel).delete(
                    if_unused=False, if_empty=False
                )


if __name__ == "__main__":
    main()
