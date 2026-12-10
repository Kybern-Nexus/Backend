# MartsPlaza Full-Stack Deployment Options & Monthly Cost Estimate

This document summarizes the monthly infrastructure cost estimates and architectural trade-offs for running the full MartsPlaza stack (**Backend API + Workers**, **Main App (`Frontend`)**, and **Admin Portal (`martsplaza-admin`)**).

Grounded in MartsPlaza's current service topology (`Backend/compose.integration.yaml`, `Frontend/cloudflare.config.ts`, `martsplaza-admin/cloudflare.config.ts`):
- **Backend workloads (7 roles):** `api`, `worker`, `worker-dialogue`, `worker-notifications`, `worker-search`, `dispatcher`, `indexer`
- **Main App (`Frontend`):** Next.js via `@vinext/cloudflare`
- **Admin App (`martsplaza-admin`):** Vite React SPA
- **Stateful dependencies:** PostgreSQL, Redis, RabbitMQ, Elasticsearch, Object Storage (R2/S3), Logs/Metrics, Transactional SMTP

---

## Stack 1: AWS ECS (Fargate) + AWS Managed Stateful Services

| Layer | Service | Launch / Staging-Prod (1 AZ, Minimal HA) | Production HA (Multi-AZ) |
| :--- | :--- | :--- | :--- |
| **Backend Compute (ECS Fargate)** | `api` (2 tasks × 0.5 vCPU / 1 GB) + 6 worker/pump tasks (0.25 vCPU / 0.5 GB each) | ~$75 – $95 | ~$170 – $220 |
| **Main App (`Frontend`)** | ECS Fargate (2 tasks × 0.5 vCPU / 1 GB) *or* Cloudflare Workers Paid (if kept on CF) | ~$30 (ECS) / $5 (CF) | ~$65 (ECS) / $20 (CF) |
| **Admin App (`martsplaza-admin`)** | S3 + CloudFront (static SPA) *or* ECS task | ~$1 – $5 | ~$5 – $10 |
| **Load Balancing & NAT** | ALB (1) + NAT Gateway (1–2 AZs + data) | ~$55 – $70 | ~$95 – $130 |
| **PostgreSQL** | Amazon RDS for PostgreSQL (`db.t4g.small` single-AZ → `db.t4g.medium` Multi-AZ) | ~$28 | ~$115 |
| **Redis** | Amazon ElastiCache (`cache.t4g.micro` → `cache.t4g.small` replication) | ~$13 | ~$55 |
| **RabbitMQ** | Amazon MQ for RabbitMQ (`mq.t3.micro` → `mq.m5.large` cluster) | ~$22 | ~$240 – $320 |
| **Elasticsearch** | Amazon OpenSearch (`t3.small.search` 1-node → `t3.medium.search` 2-node) | ~$28 | ~$120 |
| **Object Storage & Media** | Cloudflare R2 / S3 (media assets + egress) | ~$2 – $10 | ~$10 – $30 |
| **Logs, Metrics & Email** | CloudWatch / Grafana Cloud + SES/Resend | ~$15 – $30 | ~$40 – $80 |
| **Total Estimated Monthly** | | **~$270 – $330 / mo** | **~$910 – $1,180 / mo** |

> **Biggest AWS cost drivers:** Amazon MQ Multi-AZ (RabbitMQ), NAT Gateways, and Multi-AZ RDS/OpenSearch.  
> **Optimization tip:** Combining the 4 Celery queues (`worker`, `worker-dialogue`, `worker-notifications`, `worker-search`) into 1–2 multi-queue ECS services in early production trims ~$35/mo without code changes.

---

## Stack 2: Alternative Stack — Cloudflare Edge + Fly.io (or Render/Railway) + Serverless Managed Data

Run the edge apps on **Cloudflare** and the Python API/workers on **Fly.io** (or **Render** / **Railway**) near your users (e.g. `lhr` London / `fra` Frankfurt / `ams` for Nigeria latency) with lightweight managed data services:

| Layer | Alternative Managed Service | Estimated Monthly |
| :--- | :--- | :--- |
| **Main App + Admin App** | **Cloudflare Workers** (`@vinext/cloudflare` + static Assets + R2 Response Store) | **$5 – $20** |
| **Backend API + Workers** | **Fly.io** (2× `shared-cpu-2x` 1 GB for `api` + 2× `shared-cpu-1x` 512 MB consolidating workers/dispatcher/indexer) | **$25 – $45** |
| **PostgreSQL** | **Neon** (Launch/Scale) or **Supabase Pro** (managed Postgres + backups/branching) | **$19 – $25** |
| **Redis** | **Upstash Redis** (Pay-as-you-go / Pro) | **$0 – $15** |
| **RabbitMQ** | **CloudAMQP** (Little Lemur → Tough Tiger shared/dedicated RabbitMQ) | **$0 – $49** |
| **Search** | **Typesense Cloud** or **Elastic Cloud** | **$29 – $45** |
| **Media Storage & CDN** | **Cloudflare R2** (zero egress fees) | **$1 – $10** |
| **Observability** | **Grafana Cloud** (free tier → Pro) + **Sentry** | **$0 – $26** |
| **Total Estimated Monthly** | | **~$80 – $235 / mo** |

*(See Stack 3 below for an ultra-lean VM-based hybrid option at ~$45 – $95/mo.)*

---

## Stack 3: Ultra-Lean Hybrid — Cloudflare Edge + Hetzner / DigitalOcean VMs + Managed Postgres

Keep the edge apps and media on **Cloudflare**, keep **PostgreSQL managed** (so you never risk data loss or manual DB backups/failover), and run the stateless/recoverable workloads (`api`, Celery `worker`s, `dispatcher`, `indexer`, plus `Redis`, `RabbitMQ`, and `Elasticsearch`) via Docker Compose or k3s/Docker Swarm on **2–3 EU VMs** (e.g., Hetzner `CX32` / `CPX31` in Falkenstein/Helsinki or DigitalOcean `Droplets` in London/Frankfurt):

| Layer | Service | Launch (2 VMs) | HA-Lite (3 VMs + Managed DB) |
| :--- | :--- | :--- | :--- |
| **Main App + Admin App** | **Cloudflare Workers** (`@vinext/cloudflare` + static Assets + R2 Response Store) | **$5** | **$5 – $20** |
| **API + Load Balancer** | **Hetzner `CX32` (4 vCPU, 8 GB RAM)** running `api` + Cloudflare Tunnel (or DigitalOcean 4 GB Droplet) | **~$8** (Hetzner) / ~$24 (DO) | **~$16** (2× API VMs behind CF Load Balancer) |
| **Workers + Brokers + Search** | **Hetzner `CX32` (4 vCPU, 8 GB RAM)** running `worker*`, `dispatcher`, `indexer`, `Redis`, `RabbitMQ`, `Elasticsearch` | **~$8** (Hetzner) / ~$24 (DO) | **~$16 – $24** (dedicated worker VM + stateful broker/ES VM) |
| **PostgreSQL (Managed)** | **Neon Launch** / **Supabase Pro** / **DigitalOcean Managed Postgres** (automated backups + PITR) | **~$15 – $19** | **~$25 – $40** |
| **Media Storage & CDN** | **Cloudflare R2** (zero egress fees) | **$1 – $5** | **$1 – $10** |
| **Observability & Backups** | Hetzner/DO VM snapshots (~20%) + **Grafana Cloud Free** / **UptimeRobot** | **~$3** | **~$5 – $10** |
| **Total Estimated Monthly** | | **~$40 – $45 / mo (Hetzner)**<br>*(~$70 – $75 / mo on DO)* | **~$68 – $120 / mo** |

### Why Keep Postgres Managed Even on the Ultra-Lean Stack?
- **Transactional & Ledger Safety:** MartsPlaza's double-entry ledger, Payluk escrow holds, and outbox events live in PostgreSQL. Managed Postgres gives automated point-in-time recovery (PITR), encrypted backups, and zero-downtime minor upgrades for ~$15–$25/mo.
- **Zero-Trust Ingress with Cloudflare Tunnel (`cloudflared`):** Running `cloudflared` on the API VM means **no public port 80/443 or SSH needs to be exposed** on the VM firewall — all traffic enters through Cloudflare WAF & TLS.

---

## Stack Comparison

| Dimension | Stack 1: AWS ECS + AWS Managed | Stack 2: Cloudflare Edge + Fly.io + Serverless Data | Stack 3: Cloudflare Edge + Hetzner/DO VMs + Managed Postgres |
| :--- | :--- | :--- | :--- |
| **Cost** | High baseline (~$270/mo launch, ~$1,000/mo Multi-AZ HA) due to ALB, NAT, Amazon MQ, OpenSearch. | **60–75% cheaper** (~$80–$235/mo); zero NAT/ALB fees, zero R2 egress, pay-as-you-go Redis/DB. | **Lowest cost (~$40–$95/mo)**; huge RAM/CPU per dollar for Elasticsearch & RabbitMQ without per-service SaaS markups. |
| **Availability** | Strong Multi-AZ SLA (99.95%–99.99% RDS/ElastiCache/ECS) in one region. | Cloudflare edge is globally redundant (99.99%+); Fly.io multi-machine + Neon/CloudAMQP HA gives strong uptime. | Cloudflare + Managed Postgres are HA; single-VM Redis/RabbitMQ/ES has a brief outage window if a host reboots unless clustered across 3 VMs. |
| **Scalability** | Predictable ECS Target Tracking autoscaling; ~45–90s cold-start for new Fargate tasks. | Cloudflare Workers scale instantly; Fly.io machines boot in `<1–3s`; Neon/Upstash auto-scale. | Vertical scaling (resize VM in ~60s) or adding worker VMs; manual or scripted (`ansible`/`terraform`), not automatic per-request autoscaling. |
| **Reliability** | Battle-tested VPC isolation, IAM task roles, automated RDS snapshots, AWS CloudTrail/compliance readiness. | Strong isolation via Fly WireGuard + Cloudflare WAF, across multiple SaaS vendors. | Strong if Postgres is managed and `cloudflared` + private VLAN are used; **you own** OS patching, disk monitoring (ES/logs), and container restarts. |
| **Performance** | Very low intra-VPC latency (~1ms), but all user traffic routes to one AWS region. | **Fastest edge TTFB**; API calls add one hop to Fly (`lhr`/`fra`), ~60–110ms from Lagos. | **Very fast** — dedicated NVMe + unshared RAM makes Elasticsearch/RabbitMQ snappy and avoids serverless cold-starts; ~70–120ms from Lagos to EU (`fra`/`lhr`). |

## Recommendation
- **Lowest budget / full control (best ROI early on):** **Stack 3 (Cloudflare + 2 Hetzner VMs + Managed Postgres)** at **~$40–$45/mo** — gives plenty of RAM for Elasticsearch + RabbitMQ + Celery without SaaS limits, while keeping your financial ledger safe in Managed Postgres.
- **Minimal ops / zero VM maintenance:** **Stack 2 (Cloudflare + Fly.io + Serverless Data)** at **~$80–$235/mo** — best if you don't want to manage Linux VMs, OS updates, or Docker hosts.
- **Enterprise compliance / single-vendor SLA:** **Stack 1 (AWS ECS Multi-AZ)** at **~$910–$1,180/mo** once scale and compliance requirements justify it.
