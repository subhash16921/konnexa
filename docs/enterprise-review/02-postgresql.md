# Enterprise Review 02 — Azure Database for PostgreSQL (Flexible Server)

Scope: the Postgres Flexible Server in `infra/modules/postgres.bicep` + how the app
connects to it. Graded against the [WAF / Reliability guidance for PostgreSQL
Flexible Server](https://learn.microsoft.com/en-us/azure/reliability/reliability-postgresql-flexible-server)
and [HA concepts](https://learn.microsoft.com/en-us/azure/postgresql/high-availability/concepts-high-availability).

> Private networking (VNet integration / private endpoint, removing the
> `allow-azure-services` rule) is **deferred** to the security track
> ([[project-security-hardening-deferred]]) — listed below for completeness, not
> re-raised.

---

## Current state (as built)

| Aspect | Current |
|---|---|
| Engine / tier | PostgreSQL **16**, **Burstable `Standard_B1ms`** (1 vCPU) |
| Storage | **32 GB**, autogrow **not set** |
| High availability | **Disabled** (single instance) |
| Backups | **7 days**, geo-redundant **Disabled** |
| Auth | **Password only** (Entra ID auth disabled); **app connects as the server admin** (`konnexaadmin`) |
| Secret | Full `database-url` (admin pwd) in Key Vault ✅; no `sslmode` in the URL |
| Networking | Public + `allow-azure-services` (deferred) |
| Extensions | `azure.extensions = PGCRYPTO` ✅ |
| Migrations | dedicated Container Apps Job ✅ |

**Already good:** IaC, secret in Key Vault (not the repo), pgcrypto allow-listed, migrations decoupled, password never in GitHub.

---

## Findings by WAF pillar

### Reliability
1. **HA Disabled.** Prod standard is **zone-redundant HA** (physically separated primary+standby, **60–120 s** automatic failover, zero data loss). Requires **General Purpose/Memory Optimized** — HA is **not available on Burstable**. → For PRD: GP tier + zone-redundant HA.
2. **Backups: 7 days, no geo-redundancy.** Prod standard is **≥14 days + geo-redundant** (cross-region DR). → bump retention + enable geo-redundant backup for PRD.
3. **Storage autogrow not enabled.** At 32 GB the server can hit the cap and go **read-only**. → enable storage autogrow.
4. **Burstable tier** accrues CPU credits — sustained load throttles; single-AZ. Fine for DEV, not PRD.
5. **System-managed maintenance window** (random patch time). → set a **custom maintenance window** for PRD.
6. Runbook: **run `ANALYZE` after a failover** to refresh planner stats.

### Security — highest-value gaps (non-network)
1. **App connects as the *server admin*** (`konnexaadmin`). Over-privileged. Standard: a **dedicated least-privilege application role** with only the grants it needs; reserve admin for migrations/DDL. **P0.**
2. **Password-only auth; Entra ID disabled.** Standard: enable **Microsoft Entra authentication**, ideally **passwordless via the app's managed identity** (token auth) — which would also **eliminate the stored admin password** in Key Vault. Big enterprise win.
3. **No `sslmode` in the connection string.** Flexible Server enforces TLS by default, but the app URL should be explicit: **`sslmode=require`** (or `verify-full` with the CA). **P0** (cheap).
4. **Data-at-rest = service-managed keys.** Compliance-driven workloads may need **customer-managed keys (CMK)**.
5. **No threat detection.** Enable **Microsoft Defender for Cloud (open-source relational DBs)**.
6. **No audit logging.** Enable **`pgaudit`** for enterprise audit trails.
7. Admin password is static in Key Vault → define a **rotation** procedure.

### Cost
- Burstable B1ms is correctly cheap for DEV. PRD (GP + HA + geo-backup) is a real jump — **apply to PRD only**, keep DEV/SVT burstable.
- **Reserved capacity (1/3-yr)** for steady PRD (~up to 40%+ savings).
- Storage autogrow + pay-for-use avoids over-provisioning.

### Operational Excellence
- ✅ IaC + dedicated migration job.
- **No diagnostic settings.** → send server logs + metrics to **Log Analytics**; enable **Query Store / Query Performance Insight** for slow-query analysis.
- **Alerts** missing: CPU %, **storage %**, **active connections**, replication lag (once HA). 
- Document a DR runbook (geo-restore, failover, post-failover ANALYZE).

### Performance Efficiency
1. **Connection exhaustion risk.** Container Apps scale to N replicas, each with a SQLAlchemy pool → total connections ≈ `replicas × pool_size`. Burstable B1ms has a **low `max_connections`** (~35–50). With `minReplicas≥2` (Container Apps review) this can exhaust connections. → **PgBouncer** (built-in on GP, port **6432**) and/or carefully tuned SQLAlchemy `pool_size`/`max_overflow`. Note: **Burstable has no built-in PgBouncer** — another reason GP for PRD.
2. **Burstable** gives unpredictable latency under load; **GP/MemoryOptimized** for PRD concurrency.
3. Storage IOPS scale with provisioned size on Burstable — size for IOPS, not just GB.

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P0** | App connects via a **least-privilege DB role**, not the server admin | Security | Med | all |
| **P0** | Add **`sslmode=require`** to the connection string | Security | Low | all |
| **P0** | Enable **storage autogrow** | Reliability | Low | all |
| **P1** | PRD: **General Purpose** tier + **zone-redundant HA** | Reliability/Perf | Med | PRD |
| **P1** | PRD: backups **≥14 days + geo-redundant** | Reliability | Low | PRD |
| **P1** | **Passwordless Entra/managed-identity** DB auth (drops the stored password) | Security | Med-High | all |
| **P1** | **Diagnostic settings → Log Analytics** + Query Store + alerts (CPU/storage/connections) | Op-Ex | Low | all |
| **P1** | Enable **Defender for Cloud** (relational DBs) | Security | Low | PRD |
| **P2** | **PgBouncer** (on GP) + tune SQLAlchemy pool for replica count | Perf | Med | PRD |
| **P2** | `pgaudit`, **CMK**, **reserved capacity**, custom maintenance window | Sec/Cost/Op-Ex | Med | PRD |
| **Deferred** | Private access (VNet/private endpoint), remove `allow-azure-services` | Security | High | security track |

**Quickest wins (small, all envs):** least-privilege app role, `sslmode=require`, storage autogrow, diagnostic settings + alerts. The **passwordless managed-identity auth** is the standout enterprise upgrade — it removes the stored DB password entirely and pairs with the managed identity the app already uses.

---

## Sources
- [Reliability — PostgreSQL Flexible Server (WAF)](https://learn.microsoft.com/en-us/azure/reliability/reliability-postgresql-flexible-server)
- [High availability concepts](https://learn.microsoft.com/en-us/azure/postgresql/high-availability/concepts-high-availability)
- [Limits (max_connections, etc.)](https://learn.microsoft.com/en-us/azure/postgresql/configure-maintain/concepts-limits)
- [Overview / tiers](https://learn.microsoft.com/en-us/azure/postgresql/overview)
