# Enterprise Review 08 — Monitoring & Observability

Scope: `infra/modules/monitoring.bicep` (Log Analytics + Application Insights) and
how the app emits telemetry. Graded against the WAF Operational Excellence /
[health modeling](https://learn.microsoft.com/en-us/azure/well-architected/design-guides/health-modeling)
guidance and Azure Monitor best practices.

---

## Current state

| Aspect | Current |
|---|---|
| Log Analytics | `log-konnexa-{env}`, **PerGB2018**, **30-day** retention, resource-permission mode ✅ |
| App Insights | `appi-konnexa-{env}`, **workspace-based** ✅, 30-day retention |
| Container Apps logs | console (stdout/stderr) → Log Analytics ✅ |
| App telemetry | `azure-monitor-opentelemetry` is a dependency + `APPLICATIONINSIGHTS_CONNECTION_STRING` is wired — **but `configure_azure_monitor()` is never called** |
| Alerts / action groups | **none** |
| Dashboards / workbooks | **none** |
| Availability tests / SLOs | **none** |

**Already good:** workspace-based App Insights (modern), LAW resource-permission mode, Container Apps console logs flow to LAW, OTel dependency already present.

---

## Findings

### Operational Excellence — the core gaps
1. **App Insights is provisioned and wired but NOT initialized.** The SDK is installed and the connection string is in the app env, but nothing calls `configure_azure_monitor()` at startup — so there's **no distributed tracing, request/dependency telemetry, exception capture, or custom metrics** in App Insights. Only raw stdout logs reach Log Analytics. This negates most of the value of provisioning App Insights. **Fix: one call at startup** auto-instruments FastAPI + outbound requests + psycopg + redis. **P0/P1 — highest-value.**
2. **No alerts / action group.** Failures are currently invisible — nobody is notified. Standard: an **action group** (email/SMS/Teams/PagerDuty) + alerts on **availability, HTTP 5xx rate, p95 latency, Container Apps CPU/memory/replica restarts**, plus resource signals from the other reviews (**Postgres** CPU/storage%/connections, **Redis** memory/evictions, **Service Bus DLQ depth**). **P1.**
3. **No availability test.** Add an App Insights **availability (ping) test** on `/healthz` from multiple regions → external uptime signal + alert. **P1.**
4. **No dashboards/workbooks** for service health at a glance. **P2.**
5. **No SLOs / health model.** Define SLOs (availability, latency) and map signals to user-facing health (WAF health modeling). **P2.**

### Security
1. **Centralize audit logs** into LAW: Key Vault `AuditEvent`, Postgres logs, Service Bus diagnostics, ACR events (each flagged in its review). One workspace = one place to investigate. **P1.**
2. **Retention:** 30 days suits operational logs but is **short for security/audit/compliance** (often 90 d–1 yr+). Use **per-table retention** + the **archive tier** for audit data. **P2.**
3. **Scrub sensitive data** from logs/telemetry — no secrets/PII in traces or console logs. **P1 (review).**

### Cost
- LAW cost scales with ingestion. Controls: **Basic Logs** table tier for high-volume/low-value logs, **per-table retention**, a **daily ingestion cap**, and **App Insights sampling** to bound telemetry volume. **P2.**

### Performance
- Once instrumented, distributed tracing surfaces bottlenecks (DB/Redis/Twilio calls); pairs with Postgres **Query Store** (review #2). **P2.**

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P0/P1** | **Call `configure_azure_monitor()` at startup** — turn on the App Insights telemetry that's already paid for | Op-Ex | Low | all |
| **P1** | **Action group + alerts** (availability, 5xx, latency, CPU/mem; DB/Redis/SB signals) | Op-Ex/Reliability | Med | all |
| **P1** | App Insights **availability test** on `/healthz` | Reliability | Low | all |
| **P1** | **Centralize audit logs** (KV/PG/SB/ACR) into LAW; review log **PII/secret scrubbing** | Security | Med | all |
| **P2** | **Dashboards/workbooks**, **SLOs**/health model | Op-Ex | Med | all |
| **P2** | **Cost controls** (Basic Logs, per-table retention, daily cap, AI sampling); longer audit retention | Cost/Security | Low | all |

**Quickest, highest-value win:** add the **`configure_azure_monitor()`** startup call — App Insights is already provisioned and wired, so this single change unlocks full APM (traces, dependencies, exceptions) immediately. Then stand up an **action group + core alerts** so failures stop being silent.

---

## Sources
- [Health modeling for workloads (WAF)](https://learn.microsoft.com/en-us/azure/well-architected/design-guides/health-modeling)
- [Azure Monitor OpenTelemetry / configure_azure_monitor](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable)
- [Container Apps log options](https://learn.microsoft.com/en-us/azure/container-apps/log-options)
