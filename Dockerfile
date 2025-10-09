FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt . 

RUN python -m venv venv && \
    venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3-alpine

WORKDIR /app

RUN apk add --no-cache libffi libpq && \
    addgroup -g 1000 appuser && \
    adduser -u 1000 -G appuser -h /home/appuser -D appuser && \
    mkdir -p /app/logs && \
    chown -R appuser:appuser /app/logs

COPY --from=builder /app/venv /app/venv
COPY --chown=appuser:appuser --chmod=755 api/ ./api/
COPY --chown=appuser:appuser --chmod=755 main.py .
# COPY --chown=appuser:appuser --chmod=755 .env .

USER appuser

EXPOSE 8000

CMD ["venv/bin/uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]