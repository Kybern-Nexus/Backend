"""Synthetic infrastructure smoke checks; defaults are loopback-only development ports.

Override host ports with MP_*_PORT variables matching your Compose environment.
No real account, provider payment, private chat or production endpoint is used.
"""

import os
import urllib.request, urllib.error, json, time, uuid, subprocess

API_PORT = int(os.environ.get("MP_API_PORT", "8000"))
FRONTEND_PORT = int(os.environ.get("MP_FRONTEND_PORT", "3000"))
GRAFANA_PORT = int(os.environ.get("MP_GRAFANA_PORT", "3001"))
RABBIT_ADMIN_PORT = int(os.environ.get("MP_RABBIT_ADMIN_PORT", "15672"))
SEARCH_PORT = int(os.environ.get("MP_SEARCH_PORT", "9200"))
OTLP_HTTP_PORT = int(os.environ.get("MP_OTLP_HTTP_PORT", "4318"))


def request(url, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.urlopen(
        urllib.request.Request(
            url, data=data, method=method, headers={"Content-Type": "application/json"}
        ),
        timeout=10,
    )
    return r.status, r.read()


for url in [
    f"http://127.0.0.1:{API_PORT}/openapi.json",
    f"http://127.0.0.1:{FRONTEND_PORT}/login",
    f"http://127.0.0.1:{GRAFANA_PORT}/api/health",
]:
    assert request(url)[0] == 200
print("API, frontend and Grafana health: passed")
for url in [
    f"http://127.0.0.1:{GRAFANA_PORT}/api/datasources",
    f"http://127.0.0.1:{RABBIT_ADMIN_PORT}/api/overview",
]:
    try:
        request(url)
    except urllib.error.HTTPError as e:
        assert e.code == 401
    else:
        raise AssertionError("Expected authenticated administrative endpoint")
print("Unauthenticated administrative access rejected: passed")
index = "f03-smoke-" + uuid.uuid4().hex
try:
    request(
        f"http://127.0.0.1:{SEARCH_PORT}/" + index,
        {"settings": {"number_of_shards": 1, "number_of_replicas": 0}},
        "PUT",
    )
    request(
        f"http://127.0.0.1:{SEARCH_PORT}/" + index + "/_doc/check?refresh=true",
        {"kind": "synthetic"},
        "PUT",
    )
    assert (
        json.loads(
            request(f"http://127.0.0.1:{SEARCH_PORT}/" + index + "/_doc/check")[1]
        )["_source"]["kind"]
        == "synthetic"
    )
    print("Elasticsearch create/write/read: passed")
finally:
    request(f"http://127.0.0.1:{SEARCH_PORT}/" + index, method="DELETE")
trace = uuid.uuid4().hex
span = uuid.uuid4().hex[:16]
now = time.time_ns()
resource = {
    "attributes": [
        {"key": "service.name", "value": {"stringValue": "f03-verification"}}
    ]
}
assert (
    request(
        f"http://127.0.0.1:{OTLP_HTTP_PORT}/v1/traces",
        {
            "resourceSpans": [
                {
                    "resource": resource,
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": trace,
                                    "spanId": span,
                                    "name": "synthetic-readiness",
                                    "kind": 1,
                                    "startTimeUnixNano": str(now),
                                    "endTimeUnixNano": str(now + 1000000),
                                }
                            ]
                        }
                    ],
                }
            ]
        },
    )[0]
    == 200
)
assert (
    request(
        f"http://127.0.0.1:{OTLP_HTTP_PORT}/v1/logs",
        {
            "resourceLogs": [
                {
                    "resource": resource,
                    "scopeLogs": [
                        {
                            "logRecords": [
                                {
                                    "timeUnixNano": str(now),
                                    "severityNumber": 9,
                                    "severityText": "INFO",
                                    "body": {"stringValue": "F03 synthetic readiness"},
                                }
                            ]
                        }
                    ],
                }
            ]
        },
    )[0]
    == 200
)
assert (
    request(
        f"http://127.0.0.1:{OTLP_HTTP_PORT}/v1/metrics",
        {
            "resourceMetrics": [
                {
                    "resource": resource,
                    "scopeMetrics": [
                        {
                            "metrics": [
                                {
                                    "name": "martsplaza_dev_smoke",
                                    "gauge": {
                                        "dataPoints": [
                                            {"timeUnixNano": str(now), "asInt": "1"}
                                        ]
                                    },
                                }
                            ]
                        }
                    ],
                }
            ]
        },
    )[0]
    == 200
)
print("OTLP accepts synthetic traces/logs/metrics: passed")
# Verify trace export over the private Compose network, no administrative credentials.
code = (
    "import urllib.request; assert urllib.request.urlopen('http://tempo:3200/api/traces/"
    + trace
    + "',timeout=5).status == 200"
)
for attempt in range(15):
    result = subprocess.run(
        ["docker", "exec", "backend-observability-health-1", "python", "-c", code],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode == 0:
        break
    time.sleep(1)
else:
    raise AssertionError("Synthetic trace did not reach Tempo")
print("Collector to Tempo export: passed")
