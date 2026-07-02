# Enterprise Review 04 — Azure Service Bus

Scope: the Service Bus namespace/queue in `infra/modules/serviceBus.bicep` + the
app's messaging (`app/workers/service_bus.py` producers, `app/workers/*` consumers).
Graded against the [WAF service guide for Azure Service Bus](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-service-bus)
and [DLQ guidance](https://learn.microsoft.com/en-us/azure/service-bus-messaging/service-bus-dead-letter-queues).

> Private endpoint (Premium) is **deferred** to the security track
> ([[project-security-hardening-deferred]]).

---

## Current state (as built)

| Aspect | Current |
|---|---|
| Namespace | **Standard** tier |
| Queues | **only `konnexa-workflows`** (maxSize 1 GB, TTL **14 d**, **DLQ-on-expiration**, **maxDelivery 5**, lock 1 m) |
| Auth | **`RootManageSharedAccessKey`** connection string in Key Vault |
| Producers | `enqueue_workflow` → workflows; `schedule_dialler_retry` → **`konnexa-dialler-retries`** |
| Consumers | `dialler_retry_worker`, `acw_worker` exist in code — **none deployed** |
| Provisioning | uses **in-process background tasks**, not the queue (because no worker runs) |

**Already good:** sane queue policy (bounded TTL, DLQ-on-expiration, capped delivery count, lock duration), connection string in Key Vault.

---

## Findings by WAF pillar

### Reliability — biggest gaps
1. **No consumers are deployed.** Producers enqueue, but nothing drains the queues → messages sit until the **14-day TTL** dead-letters them. Either deploy a **consumer** (a worker Container App or a **KEDA queue-length-scaled** job) or formally treat the queue paths as unused. **P1 (functional).**
2. **`konnexa-dialler-retries` queue is missing from IaC.** The app sends to it (`schedule_dialler_retry`), but `serviceBus.bicep` only creates `konnexa-workflows` → sends would fail with `MessagingEntityNotFound` once Service Bus is configured. **P0 — add the queue (or remove the code path).**
3. **No DLQ monitoring.** There's no automatic DLQ cleanup; un-watched DLQs are the most common Service Bus operational miss. → **alert on DLQ depth** + a remediation/resubmit runbook. **P1.**
4. **Standard tier = no geo-DR.** Premium adds **geo-replication / geo-disaster-recovery** for multi-region (PRD consideration).

### Security
1. **Root SAS key** (`RootManageSharedAccessKey`) — grants **Manage + Send + Listen** over the whole namespace; over-privileged (flagged in the security review). Standard: **managed identity + RBAC** — **Azure Service Bus Data Sender** on the API, **Data Receiver** on consumers — which also **removes the connection string** from Key Vault. Fallback: least-privilege **SAS per queue** (Send-only / Listen-only). **P1 (high-value).**
2. ✅ TLS by default.
3. Private endpoint (Premium) — **deferred** (security track).

### Cost
- **Standard** (pay-per-operation) is correct for current scale. **Premium** is a large step (dedicated messaging units) — only when **geo-DR / private-link / predictable high throughput** is required. Keep Standard until justified.

### Operational Excellence
1. **DLQ alerting + runbook** (inspect → remediate → resubmit). **P1.**
2. **Diagnostics → Log Analytics**: incoming/outgoing, DLQ count, throttled requests, active connections. **P1.**
3. **Duplicate detection** — enable on the workflow queue (`requiresDuplicateDetection`, small window) if producers may resend, to avoid double-processing. **P2.**
4. **Idempotent consumers** — delivery is at-least-once; ensure handlers are idempotent (the provisioning handler already is).

### Performance Efficiency
- Standard has throughput ceilings; Premium for predictable high throughput. Use **batch send/receive** and tune **prefetch** on consumers. Consider **sessions** only if per-entity ordering (e.g., per-org) is actually required (adds complexity).

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P0** | Add the missing **`konnexa-dialler-retries`** queue to IaC (or remove the code path) | Reliability | Low | all |
| **P1** | Decide consumer strategy: deploy a **KEDA-scaled worker** to drain queues, or keep in-process | Reliability | Med | all |
| **P1** | **Managed identity + RBAC** (Data Sender/Receiver) instead of root SAS (drop the connection string) | Security | Med | all |
| **P1** | **DLQ alerting** + diagnostics → Log Analytics | Op-Ex | Low | all |
| **P2** | Duplicate detection; idempotent-consumer review; prefetch/batch tuning | Op-Ex/Perf | Low-Med | all |
| **P2** | **Premium** for geo-DR (multi-region) | Reliability | High | PRD |
| **Deferred** | Private endpoint (Premium) | Security | High | security track |

**Quickest wins:** add the dialler-retries queue (P0), DLQ alerts + diagnostics. The recurring enterprise theme across DB/Redis/Service Bus is the same: **move from stored keys/SAS to managed-identity + RBAC.**

---

## Sources
- [WAF service guide — Azure Service Bus](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-service-bus)
- [Service Bus dead-letter queues](https://learn.microsoft.com/en-us/azure/service-bus-messaging/service-bus-dead-letter-queues)
- [Advanced features (sessions, dedup, geo)](https://learn.microsoft.com/en-us/azure/service-bus-messaging/advanced-features-overview)
