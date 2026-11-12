"""Verify the local collector privacy transform through real OTLP/Prometheus traffic.

Uses only the cached image of an existing local collector and an owned temporary
metrics-only container. Never sends a real user record or uses a live provider.
"""

import argparse
import json
import os
import pathlib
import subprocess
import tempfile
import time
import uuid

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--collector-container", default="backend-collector-1")
parser.add_argument("--output", type=pathlib.Path, required=True)
args = parser.parse_args()

import requests
import yaml

root = pathlib.Path(__file__).resolve().parents[1]
config = yaml.safe_load((root / "ops/observability/collector.yaml").read_text())
probe = {
    "receivers": {"otlp": {"protocols": {"http": {"endpoint": "0.0.0.0:4318"}}}},
    "processors": {
        "transform/privacy": {
            "error_mode": "ignore",
            "metric_statements": config["processors"]["transform/privacy"][
                "metric_statements"
            ],
        },
        "batch": {"timeout": "100ms"},
    },
    "exporters": {"prometheus": {"endpoint": "0.0.0.0:8889"}},
    "service": {
        "pipelines": {
            "metrics": {
                "receivers": ["otlp"],
                "processors": ["transform/privacy", "batch"],
                "exporters": ["prometheus"],
            }
        }
    },
}
temporary = tempfile.TemporaryDirectory(prefix="martsplaza-collector-probe-")
path = pathlib.Path(temporary.name) / "collector.yaml"
path.write_text(yaml.safe_dump(probe))
path.chmod(0o644)
env = {
    k: v
    for k, v in os.environ.items()
    if k
    not in {
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_TLS",
        "DOCKER_TLS_VERIFY",
        "DOCKER_CERT_PATH",
    }
}


def docker(args):
    r = subprocess.run(
        ["docker", "--host=unix:///var/run/docker.sock", *args],
        env=env,
        check=False,
        timeout=30,
        capture_output=True,
        text=True,
    )
    if r.returncode:
        raise RuntimeError(r.stderr[-1000:])
    return r.stdout.strip()


name = "martsplaza-lane-probe-" + uuid.uuid4().hex[:10]
created = False
try:
    image = docker(["inspect", args.collector_container, "--format", "{{.Image}}"])
    version = docker(
        ["exec", args.collector_container, "/otelcol-contrib", "--version"]
    )
    docker(
        [
            "create",
            "--pull=never",
            "--name",
            name,
            "--memory",
            "128m",
            "--cpus",
            "0.5",
            "-p",
            "127.0.0.1::4318",
            "-p",
            "127.0.0.1::8889",
            image,
            "--config=/probe.yaml",
        ]
    )
    created = True
    docker(["cp", str(path), name + ":/probe.yaml"])
    docker(["start", name])
    otlp = docker(["port", name, "4318/tcp"])
    metrics = docker(["port", name, "8889/tcp"])
    assert otlp.startswith("127.0.0.1:") and metrics.startswith("127.0.0.1:")
    points = []
    for lane, outcome, value in [
        ("critical", "pending", 7),
        ("PRIVATE_CANARY", "dead", 1),
        (123456789, "published", 2),
    ]:
        points.append(
            {
                "attributes": [
                    {
                        "key": "lane",
                        "value": {"stringValue": lane}
                        if isinstance(lane, str)
                        else {"intValue": str(lane)},
                    },
                    {"key": "outcome", "value": {"stringValue": outcome}},
                    {
                        "key": "store_id",
                        "value": {"stringValue": "PRIVATE_STORE_CANARY"},
                    },
                ],
                "timeUnixNano": str(time.time_ns()),
                "asInt": str(value),
            }
        )
    payload = {
        "resourceMetrics": [
            {
                "resource": {
                    "attributes": [
                        {
                            "key": "service.name",
                            "value": {"stringValue": "martsplaza-lane-probe"},
                        },
                        {
                            "key": "private_store",
                            "value": {"stringValue": "PRIVATE_RESOURCE_CANARY"},
                        },
                    ]
                },
                "scopeMetrics": [
                    {
                        "scope": {"name": "synthetic-probe"},
                        "metrics": [
                            {
                                "name": "martsplaza.outbox.lane.records",
                                "unit": "{record}",
                                "gauge": {"dataPoints": points},
                            }
                        ],
                    }
                ],
            }
        ]
    }
    for _ in range(40):
        try:
            response = requests.post(
                "http://" + otlp + "/v1/metrics", json=payload, timeout=2
            )
            response.raise_for_status()
            break
        except requests.ConnectionError:
            time.sleep(0.2)
    else:
        raise AssertionError("Owned collector did not start")
    for _ in range(40):
        response = requests.get("http://" + metrics + "/metrics", timeout=2)
        response.raise_for_status()
        data = response.text
        if "martsplaza_outbox_lane_records{" in data:
            break
        time.sleep(0.2)
    assert 'lane="critical"' in data
    assert "PRIVATE_" not in data and "store_id" not in data and "123456789" not in data
    result = {
        "collector_version": version,
        "real_otlp_to_prometheus": True,
        "known_lane_preserved": True,
        "unknown_string_and_integer_lanes_removed": True,
        "private_point_and_resource_keys_removed": True,
    }
finally:
    if created:
        removal = subprocess.run(
            ["docker", "--host=unix:///var/run/docker.sock", "rm", "-f", name],
            env=env,
            check=False,
            timeout=30,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if removal.returncode:
            raise RuntimeError("Owned collector cleanup failed")
    temporary.cleanup()
result["owned_collector_removed"] = True
args.output.write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result))
