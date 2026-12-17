# syntax=docker/dockerfile:1
# Supported musl wheels are available for all compiled application dependencies.
FROM python:3.14.10-alpine3.24@sha256:5862d971d1f0ae26b258cefa4e893556b1d3aba81bd2ff30888704ad378bab67 AS python-base

FROM python-base AS base

# Each CI run refreshes runtime OS fixes without invalidating hashed dependencies.
ARG SECURITY_PATCH_REVISION=local

# Apply supported-distribution security fixes without baking a local proxy CA in.
RUN --mount=type=secret,id=proxy_ca \
    test -n "$SECURITY_PATCH_REVISION" && \
    SSL_CERT_FILE="$(if [ -f /run/secrets/proxy_ca ]; then echo /run/secrets/proxy_ca; else echo /etc/ssl/certs/ca-certificates.crt; fi)" \
    apk upgrade --no-cache

FROM python-base AS builder
WORKDIR /app
COPY requirements.txt .

# http-ece builds a pure-Python wheel; no compiler or system libpq is required.
RUN --mount=type=secret,id=proxy_ca \
    export PIP_CERT="$(if [ -f /run/secrets/proxy_ca ]; then echo /run/secrets/proxy_ca; else echo /etc/ssl/certs/ca-certificates.crt; fi)" && \
    python -m venv venv && \
    venv/bin/pip install --upgrade pip && \
    venv/bin/pip install --no-cache-dir --no-compile --require-hashes -r requirements.txt && \
    venv/bin/python -m pip uninstall --yes pip && \
    find /app/venv -type f -name "*.pyc" -delete

FROM base AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1

# Immutable runtime: dependencies change through the hashed build, never pip.
RUN python -m pip uninstall --yes pip && \
    rm -rf /usr/local/lib/python3.14/ensurepip && \
    addgroup -S appuser && adduser -S -G appuser appuser && \
    mkdir -p /app/logs /app/var/public-media && chown -R appuser:appuser /app

COPY --from=builder /app/venv /app/venv
COPY --chown=appuser:appuser api/ ./api/
COPY --chown=appuser:appuser main.py .
COPY --chown=appuser:appuser scripts/import_merchant_waitlist.py ./scripts/import_merchant_waitlist.py
COPY --chown=appuser:appuser scripts/support_staff.py ./scripts/support_staff.py
COPY --chown=appuser:appuser scripts/reconcile_release_reviews.py ./scripts/reconcile_release_reviews.py
COPY --chown=appuser:appuser scripts/probe_payluk_claim.py ./scripts/probe_payluk_claim.py
COPY --chown=appuser:appuser scripts/report_payluk_claim_webhooks.py ./scripts/report_payluk_claim_webhooks.py
COPY --chown=appuser:appuser alembic.ini .

USER appuser
EXPOSE 8000
CMD ["venv/bin/python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
