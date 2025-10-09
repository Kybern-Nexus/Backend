# Stage 1: Builder
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency file
COPY requirements.txt .

# Create virtual environment and install dependencies
RUN python -m venv venv && \
    venv/bin/pip install --upgrade pip && \
    venv/bin/pip install --no-cache-dir -r requirements.txt

# Stage 2: Runtime
FROM python:3.12-slim AS runtime

WORKDIR /app

# 🧩 Install only runtime libraries (NOT dev headers)
RUN apt-get update && apt-get install -y \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN addgroup --system appuser && adduser --system --ingroup appuser appuser && \
    mkdir -p /app/logs && chown -R appuser:appuser /app

# Copy venv and app code
COPY --from=builder /app/venv /app/venv
COPY --chown=appuser:appuser api/ ./api/
COPY --chown=appuser:appuser main.py .

USER appuser

EXPOSE 8000

# Use python -m uvicorn for reliability
CMD ["venv/bin/python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
