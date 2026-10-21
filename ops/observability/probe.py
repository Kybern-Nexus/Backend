"""Readiness checks for distroless backends; no application payloads or credentials."""
import urllib.request
for url in ['http://collector:13133/', 'http://prometheus:9090/-/ready', 'http://loki:3100/ready', 'http://tempo:3200/ready', 'http://alertmanager:9093/-/ready', 'http://grafana:3000/api/health']:
    with urllib.request.urlopen(url, timeout=3) as response:
        if response.status != 200:
            raise SystemExit(1)
