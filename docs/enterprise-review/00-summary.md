# Enterprise Review — Summary & Consolidated Backlog

Component-by-component review of the Konnexa platform against Azure Well-Architected
+ CCaaS/enterprise standards. Each component has its own doc; this consolidates the
**cross-cutting themes** and a **single prioritized backlog** to implement from.

| # | Component | Doc |
|---|-----------|-----|
| 1 | Azure Container Apps | [01](01-container-apps.md) |
| 2 | PostgreSQL Flexible Server | [02](02-postgresql.md) |
| 3 | Azure Managed Redis | [03](03-redis.md) |
| 4 | Service Bus | [04](04-service-bus.md) |
| 5 | Key Vault | [05](05-key-vault.md) |
| 6 | ACR + image supply chain | [06](06-acr.md) |
| 7 | Managed Identity / IAM | [07](07-iam.md) |
| 8 | Monitoring & Observability | [08](08-monitoring.md) |
| 9 | FastAPI backend | [09](09-fastapi-backend.md) |
| 10 | Next.js frontend | [10](10-nextjs-frontend.md) |
| 11 | Data model & migrations | [11](11-data-model-migrations.md) |
| 12 | CI/CD & testing | [12](12-cicd-testing.md) |

> **Network isolation** (VNet, private endpoints, internal ingress, WAF) stays on the
> **deferred security track** (`docs/securityReview.md`, [[project-security-hardening-deferred]])
> until a real enterprise client — excluded from the backlog below by design.

---

## Cross-cutting themes (fix once, benefits many)

1. **Passwordless: managed identity + RBAC everywhere.** Postgres, Redis, Service Bus still authenticate with **stored secrets/keys**; Key Vault + ACR already use managed identity. Extending MI auth to the three data services removes most stored secrets (and the rotation burden). The runtime identity then gains least-privilege data-plane roles (PG Entra login, Redis Data, SB Sender/Receiver).
2. **Turn on observability.** **App Insights is provisioned but never initialized** (one startup call fixes it); **no alerts** on any resource; **no diagnostic settings** (KV audit, PG, SB, ACR) flowing to Log Analytics.
3. **One Defender for Cloud purchase** covers Postgres + container registries + container runtime (#2, #6, #1).
4. **Test gating is absent.** CI never runs `pytest`/migration tests; backs the gaps in #9/#11/#12.
5. **Reliability for PRD** (single-instance today): Container Apps min-replicas/zone-redundancy, Postgres HA + geo-backups, Redis HA — all "GeneralPurpose/PRD-tier" upgrades to apply to PRD only.

---

## Consolidated backlog

### 🔴 P0 — real vulnerabilities (do first)
- **Cross-tenant auth bypass:** disable the **`X-Organization-Id`** fallback outside test/local (#9).
- **Forgeable tokens:** strong **`JWT_SECRET_KEY`** from Key Vault in every env; fail-fast on the default (#9).

### 🟠 P1 — high-value (small→medium)
**Security**
- Enable **Twilio webhook signature validation** in prod; **security-headers** middleware (api #9) + **CSP/secure-cookie/headers** (web #10); **rate-limit auth endpoints** (#9).
- **Passwordless MI auth** for Postgres/Redis/Service Bus (drops stored secrets) (#2/#3/#4).
- Drop **`Contributor`** from deploy SPs → scoped custom role (#7).
- **SHA-pin actions**, **Dependabot**, **secret scanning/push protection**, **CodeQL** (#12).
- **Key Vault:** diagnostic/audit logging; **purge protection + 90-day retention** (SVT/PRD) (#5).
- **Defender for Containers/DBs** (#6/#2).

**Observability**
- **`configure_azure_monitor()`** at startup — turn on App Insights APM (#8).
- **Action group + alerts** (availability, 5xx, latency, CPU/mem; PG storage/connections, Redis memory/evictions, **SB DLQ depth**) + **availability test** on `/healthz` (#8).
- Centralize audit logs (KV/PG/SB/ACR) → Log Analytics (#8).

**Reliability / Perf**
- Container Apps: **startup+full probes** (web has none), per-env **min-replicas≥2 (PRD)** (#1).
- Postgres: **least-privilege app role** (not admin), **`sslmode=require`**, **storage autogrow** (#2); PRD: **GeneralPurpose + zone-redundant HA + ≥14d geo-backups**.
- Redis: **reuse a single client** (`get_redis` is per-call) + retries/timeouts (#3).
- **Index all FK columns** (esp. `organization_id`) (#11).
- **Row-Level Security** for DB-enforced tenant isolation (backstops the #9 bypass) (#11).
- **Service Bus:** add the missing **`konnexa-dialler-retries`** queue (#4); decide consumer/worker strategy; managed identity + RBAC (drop root SAS); DLQ alerting.

**Engineering process**
- Fix the **5 webhook tests** → add **pytest + migration gate** to PR validation (#12).
- **PRD environment protection** (required reviewers) (#12).
- ACR **retention/cleanup** (scheduled `acr purge`) (#6).

### 🟡 P2 — refinements
Per-workload identities; least-privilege KV role; CHECK/enum constraints; break the `calls↔campaign_calls` FK cycle; Alembic naming convention; blue/green revisions; dashboards/SLOs; RSC/server rendering + web telemetry + a11y; Premium tiers for geo-DR; reason/disposition org-config; ACW for inbound; image signing/provenance.

---

## Suggested implementation order (when we build)
1. **P0s** (two small code/config fixes — close real holes).
2. **Observability quick wins** (`configure_azure_monitor` + alerts) — so everything after is measurable.
3. **Passwordless MI sweep** (PG/Redis/SB) + drop Contributor — biggest security surface reduction.
4. **Test gate** (fix webhook tests → pytest + migration in CI) + supply-chain scanning.
5. **Reliability/PRD-tier** changes (HA, replicas, autogrow, FK indexes, RLS).
6. **P2 refinements.**
