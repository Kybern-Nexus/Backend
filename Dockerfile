# syntax=docker/dockerfile:1
# Supported musl wheels are available for all compiled application dependencies.
FROM python:3.14.9-alpine3.24@sha256:dbeb11d16bb95c3a7e3c25c842cb9f20cbc8c18f8be0461a4a0dcc861ad386a0 AS base

# Apply supported-distribution security fixes without baking a local proxy CA in.
RUN --mount=type=secret,id=proxy_ca \
    SSL_CERT_FILE="$(if [ -f /run/secrets/proxy_ca ]; then echo /run/secrets/proxy_ca; else echo /etc/ssl/certs/ca-certificates.crt; fi)" \
    apk upgrade --no-cache

FROM base AS builder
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
COPY --chown=appuser:appuser alembic.ini .

USER appuser
EXPOSE 8000
CMD ["venv/bin/python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
