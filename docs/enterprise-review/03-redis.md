# Enterprise Review 03 — Azure Managed Redis

Scope: the Managed Redis instance in `infra/modules/redis.bicep` + how the app uses
Redis (`app/core/redis.py`, caching, idempotency, rate-limiting, SSE pub/sub).
Graded against [Azure Managed Redis best practices](https://learn.microsoft.com/en-us/azure/redis/best-practices-development)
and [architecture](https://learn.microsoft.com/en-us/azure/redis/architecture).

> Private networking (private endpoint, disable public access) is **deferred** to
> the security track ([[project-security-hardening-deferred]]).

---

## Current state (as built)

| Aspect | Current |
|---|---|
| Service | **Azure Managed Redis** (`Microsoft.Cache/redisEnterprise`), **`Balanced_B0`** (entry tier) |
| Database | single `default`, **TLS (`Encrypted`)**, port 10000, **EnterpriseCluster** policy, **`AllKeysLRU`** eviction |
| Auth | **Access key** in the `redis-url` secret (Key Vault) |
| HA / persistence | not explicitly set in IaC |
| App client | `get_redis()` returns **a NEW `redis.from_url(...)` client on every call** (no reuse) |
| App uses | cache (`app/core/cache.py`), idempotency, rate-limit (SlowAPI), **pub/sub** for dialler + call SSE |

**Already good:** TLS-only (`rediss://`), key in Key Vault (not the repo), correct **EnterpriseCluster** policy for the non-cluster-aware `redis-py` client, sensible cache eviction.

---

## Findings by WAF pillar

### Operational Excellence — top app-side gap
1. **`get_redis()` builds a brand-new client (and connection pool) on every call.** This churns connections and defeats pooling. Standard: a **single shared client** (module-level singleton / `lru_cache`) reused across requests. **P0 — cheap, high-value.**
2. **No connection resilience config.** For a managed service that does maintenance/failover, configure `redis-py` **retries + backoff, socket/connect timeouts, and `health_check_interval`** so transient drops self-heal. **P1.**
3. **No diagnostics / alerts.** Send metrics to Log Analytics; alert on **used-memory %, evicted keys, connection count, CPU, latency**. **P1.**

### Security
1. **Access-key auth.** Standard: **Microsoft Entra ID authentication** with the app's **managed identity** — removes the stored key from Key Vault entirely (same passwordless win as Postgres). **P1.**
2. ✅ TLS enforced (`Encrypted`); ensure **min TLS 1.2**.
3. **Don't store regulated/sensitive data** in Redis — confirm only cache + ephemeral keys (idempotency/rate-limit/transient SSE), no long-lived PII.
4. Access-key **rotation** procedure (until Entra auth lands).
5. Private endpoint / disable public access — **deferred** (security track).

### Reliability
1. **HA not explicit in IaC.** Managed Redis replicates internally, but **confirm/enable HA** for PRD (and verify the chosen SKU supports it).
2. **Eviction risk from mixing workloads.** One DB holds cache **and** idempotency/rate-limit keys under **`AllKeysLRU`** — under memory pressure it can evict **idempotency** keys, risking duplicate processing. Mitigate: ensure all such keys have TTLs and consider **`volatile-lru`** (evict only keys with a TTL) or separate concerns/sizing. **P1.**
3. **Persistence off** is acceptable for a pure cache, but our idempotency/rate-limit data is in here too — a failover/restart loses it (tolerable, but **document** it). Enable persistence only if data-loss-sensitive.
4. No **active geo-replication** — a PRD DR consideration.

### Cost
- `Balanced_B0` is right for DEV. Size PRD by **memory + throughput**; use **reserved capacity** for steady PRD.

### Performance Efficiency
1. **Client reuse** (Op-Ex #1) is also the main perf fix.
2. **EnterpriseCluster vs OSS:** OSS clustering yields higher throughput but needs a cluster-aware client; EnterpriseCluster (current) is the right compatibility choice now — revisit at high throughput.
3. Use **pipelining/batching** on hot paths; avoid `KEYS` (use `SCAN`); watch for large keys.

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P0** | Reuse a **single Redis client** (cache `get_redis`) | Op-Ex/Perf | Low | all |
| **P1** | `redis-py` **retries + timeouts + health_check_interval** | Reliability | Low | all |
| **P1** | **Entra ID / managed-identity** auth (drop the stored key) | Security | Med | all |
| **P1** | **Diagnostics → Log Analytics + alerts** (memory/evictions/connections) | Op-Ex | Low | all |
| **P1** | Confirm/enable **HA** for PRD; ensure idempotency/rate-limit keys all carry TTLs (eviction safety) | Reliability | Low-Med | PRD |
| **P2** | `volatile-lru` or workload separation; reserved capacity; active geo-replication | Reliability/Cost | Med | PRD |
| **Deferred** | Private endpoint, disable public access | Security | High | security track |

**Quickest wins (all envs, small):** cache the Redis client, add retry/timeout/health-check config, and wire diagnostics + alerts. The **Entra managed-identity auth** is the standout enterprise upgrade (removes the access key).

---

## Sources
- [Azure Managed Redis best practices (development)](https://learn.microsoft.com/en-us/azure/redis/best-practices-development)
- [Managed Redis architecture](https://learn.microsoft.com/en-us/azure/redis/architecture)
- [What is Azure Managed Redis?](https://learn.microsoft.com/en-us/azure/redis/overview)
