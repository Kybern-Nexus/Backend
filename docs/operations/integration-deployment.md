# MartsPlaza Shared Integration Deployment Runbook

This runbook documents how to deploy, update, monitor, restart, and roll back the isolated `martsplaza-integration` Docker Compose stack on the shared AWS EC2 host (`18.203.162.96`).

> **Critical Safety Rule (Shared EC2 Host)**
> This EC2 instance hosts Kybern Nexus staging and other services.
> **Never** run `docker system prune -a`, `docker volume prune`, `systemctl restart docker`, or `docker compose down` on other projects. Always scope commands to `/opt/martsplaza-integration` and `-f compose.integration.yaml`.

---

## 1. Stack Overview (`martsplaza-integration`)

| Service | Purpose | Memory Limit | Host Port |
| --- | --- | --- | --- |
| `elasticsearch` | Single-node product search (`8.19.5`, `-Xms256m -Xmx256m`) | 512 MiB | None (internal) |
| `migrate` | One-shot Alembic migrations (`alembic upgrade head`) | 256 MiB | None |
| `api` | FastAPI + Uvicorn HTTP & WebSocket server | 384 MiB | `127.0.0.1:8000` |
| `worker` | Celery critical lane (`martsplaza.tasks.v1`) | 256 MiB | None |
| `worker-dialogue` | Celery dialogue lane (`martsplaza.tasks.v1.dialogue`) | 192 MiB | None |
| `worker-notifications` | Celery notifications lane (`martsplaza.tasks.v1.notifications`) | 192 MiB | None |
| `worker-search` | Celery search projection lane (`martsplaza.tasks.v1.search`) | 192 MiB | None |
| `dispatcher` | Durable outbox publisher (`api.infrastructure.jobs.pump`) | 192 MiB | None |
| `indexer` | Elasticsearch indexing loop (`api.modules.search.pump run`) | 192 MiB | None |

Managed external services (zero additional EC2 containers):
- **PostgreSQL**: Neon (`DB_SSLMODE=require`, `DB_POOL_SIZE=2`, `DB_POOL_MAX_OVERFLOW=3`)
- **Redis**: Redis Cloud (`redis://...`)
- **RabbitMQ**: CloudAMQP (`amqps://...`)
- **Object Storage**: Cloudflare R2 (`MEDIA_DRIVER=s3`)

---

## 2. Initial Setup & Deployment

1. Sync or clone the `Backend` repository into `/opt/martsplaza-integration`.
2. Copy `.env.integration.example` to `.env.integration` (`chmod 600 .env.integration`) and populate credentials.
3. Set `MARTSPLAZA_IMAGE` in `.env.integration` to the exact validated repository
   digest from the successful backend Actions build summary. A mutable integration
   tag is no longer published or silently selected. Never copy credentials into
   Actions verification jobs.
4. Validate and start the scoped stack:
   ```bash
   cd /opt/martsplaza-integration
   docker compose -f compose.integration.yaml --env-file .env.integration config --quiet
   docker compose -f compose.integration.yaml --env-file .env.integration pull
   docker compose -f compose.integration.yaml --env-file .env.integration up -d --wait --wait-timeout 240
   ```

---

## 3. Health Checks & Logs

Check container status and health:
```bash
cd /opt/martsplaza-integration
docker compose -f compose.integration.yaml --env-file .env.integration ps -a
```

Check Alembic migration output:
```bash
docker compose -f compose.integration.yaml --env-file .env.integration logs migrate
```

Tail logs for API, workers, dispatcher, or indexer:
```bash
docker compose -f compose.integration.yaml --env-file .env.integration logs -f --tail=100 api dispatcher indexer
docker compose -f compose.integration.yaml --env-file .env.integration logs -f --tail=100 worker worker-dialogue worker-notifications worker-search
```

Check resource usage without affecting other workloads:
```bash
docker stats --no-stream
free -h
df -h /
```

---

## 4. Updates & Rollback

### Update (validated CI image)

Development pushes first pass the required tests and security gates in
`.github/workflows/deploy-integration.yaml`. The pipeline publishes the scanned
candidate and passes its exact digest to EC2. It waits for the scoped stack to
be healthy, then persists that successful digest to the private env file.
A manual workflow dispatch runs checks only; it does not deploy.

For a manual update using an already validated image, set its exact digest in
`.env.integration`, then run:

```bash
cd /opt/martsplaza-integration
docker compose -f compose.integration.yaml --env-file .env.integration config --quiet
docker compose -f compose.integration.yaml --env-file .env.integration pull
docker compose -f compose.integration.yaml --env-file .env.integration up -d --remove-orphans --wait --wait-timeout 240
```

Do not print the rendered Compose configuration: it contains private settings.
See [the DevSecOps pipeline guide](../security/devsecops-pipeline-2026-11-25.md)
for test services, reports, action pins and credential boundaries.

### Rollback
1. Set `MARTSPLAZA_IMAGE` in `.env.integration` to a previously validated image digest after checking schema and security compatibility.
2. Re-apply:
   ```bash
   cd /opt/martsplaza-integration
   docker compose -f compose.integration.yaml --env-file .env.integration up -d --remove-orphans
   ```
3. Only downgrade Alembic migrations if a backward-incompatible schema change was introduced and verified safe.

### Restart / Stop Only MartsPlaza Integration
```bash
cd /opt/martsplaza-integration
docker compose -f compose.integration.yaml --env-file .env.integration restart api
# To stop only martsplaza-integration (never touches Kybern containers):
docker compose -f compose.integration.yaml --env-file .env.integration down
```

---

## 5. Nginx Reverse Proxy & HTTPS

Nginx site config `/etc/nginx/sites-available/api-dev.martsplaza.com` proxies `https://api-dev.martsplaza.com` to `http://127.0.0.1:8000` with WebSocket upgrade headers (`Upgrade`, `Connection "upgrade"`, `proxy_read_timeout 3600s`) and `client_max_body_size 16m` for image uploads.

To test and reload Nginx safely:
```bash
sudo nginx -t && sudo systemctl reload nginx
```
