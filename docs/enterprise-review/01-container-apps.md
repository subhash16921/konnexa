# Enterprise Review 01 — Azure Container Apps

Component-by-component enterprise-standards review. Scope: the Container Apps
**environment (CAE)** and the **api / web** apps + **migrate job** defined in
`infra/modules/containerApps.bicep`. Graded against the [Azure Well-Architected
Framework service guide for Container Apps](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-container-apps)
and the [Reliability guide](https://learn.microsoft.com/en-us/azure/reliability/reliability-container-apps).

> Network isolation items (private endpoints, internal ingress, VNet injection,
> WAF/App Gateway) are **intentionally deferred** until a real enterprise client
> (see `project-security-hardening-deferred`). They're listed here for
> completeness but not re-raised as immediate actions.

---

## Current state (DEV, as built)

| Area | Current |
|---|---|
| Environment | Consumption-only CAE; logs → Log Analytics (customerId + sharedKey). **No** zone redundancy, **no** workload profile, **no** VNet. |
| API app | UserAssigned MI ✅, external ingress :8000, `allowInsecure:false` (HTTPS) ✅, ACR pull via MI ✅, KV-backed secrets via MI ✅. Liveness + Readiness probes on `/healthz`; **no startup probe**. CPU 0.5 / Mem 1Gi. Scale **min 1 / max 3**, http-concurrency=50. Single-revision mode. |
| Web app | Same identity/ingress/HTTPS. **No health probes.** Scale min 1 / max 3. |
| Migrate job | Manual-trigger job, runs Alembic. ✅ Good pattern. |
| IaC / CI-CD | Fully Bicep + GitHub Actions; infra deploy now preserves running images. ✅ |

**Already strong:** managed identity everywhere (no stored creds), HTTPS-only ingress, Key Vault secret references, private ACR via MI, IaC, dedicated migration job, app-level OpenTelemetry (`azure-monitor-opentelemetry`).

---

## Findings by WAF pillar

### Reliability — biggest gap area

1. **No zone redundancy.** The CAE has no `zoneRedundant`. WAF: *enable availability-zone support so replicas spread across zones*; a single zone outage currently takes the app down. **Action:** set `zoneRedundant: true` on the managed environment (set at creation — needs env recreate; do at next env rebuild). Most beneficial with ≥3 replicas.
2. **`minReplicas: 1` on public apps.** WAF explicitly: *for ingress-exposed apps use **at least 3 replicas***. With min 1, every revision rollout / node move / zone event is a brief full outage and there's no load headroom. **Action (prod):** `minReplicas: 2–3` for api and web. (DEV can stay 1 for cost.)
3. **`maxReplicas: 3` is low headroom.** Fine for DEV; raise for prod after load testing.
4. **No startup probe; web has no probes at all.** WAF recommends startup+liveness+readiness on every app. **Action:** add a startup probe to api; add liveness+readiness+startup to **web** (currently none). WAF-recommended probe tuning: liveness `failureThreshold 3 / period 10 / timeout 5 / initialDelay 10`; readiness `failureThreshold 60 / period 1 / timeout 1`; startup `failureThreshold 60 / period 1`.
5. **Single region, no DR.** No multi-region + Front Door/Traffic Manager. Acceptable now; document as a known RTO/RPO limit for the enterprise pitch.

### Security

- ✅ Managed identity, HTTPS-only, KV secrets, MI-based ACR pull — all aligned with WAF.
- **API ingress is public/external.** WAF + Azure Policy ("external network access should be disabled", "public network access should be disabled") want the API **internal**, fronted by **App Gateway/Front Door WAF**. *(Deferred — VNet track.)*
- **No platform authentication (Easy Auth).** Azure Policy "Authentication for Container Apps should be enabled" — anonymous requests reach the container (app does its own JWT, but there's no platform pre-auth layer). Low priority given app-level JWT.
- **No service-to-service mTLS/peer auth** on the environment. Low impact today (api↔web is the only internal hop) but enable env peer authentication when internal traffic grows.
- **Image hardening / scanning** — covered in the ACR review; enable **Microsoft Defender for Containers** to scan ACR images.

### Cost

- Consumption plan is cost-appropriate. Consider **Azure savings plan for compute** only once prod load is steady (≤17% off).
- **Rightsizing:** 0.5 vCPU / 1 GiB is a reasonable default — review against actual `metrics` after real traffic.
- **Scale-to-zero** is unused (min 1). For **DEV/SVT** non-critical apps, `minReplicas: 0` would cut idle cost (at the price of cold starts). Keep min ≥2 in prod.

### Operational Excellence

- ✅ IaC + CI/CD + consistent tags (`defaultTags`).
- **Single-revision mode = no blue/green or canary.** WAF recommends multiple-revision mode + traffic splitting for safe rollouts/instant rollback. **Action (prod):** consider multiple-revision mode with label-based traffic shifting.
- **Managed OpenTelemetry agent not enabled.** The app self-instruments, but the CAE-level [managed OTel agent](https://learn.microsoft.com/en-us/azure/container-apps/opentelemetry-agents) gives standardized traces/metrics/logs with no app code. **Action:** enable on the environment.
- **Diagnostic settings & Azure Policy.** Add a formal diagnostic setting on the managed environment and apply the [Container Apps built-in policies](https://learn.microsoft.com/en-us/azure/container-apps/policy-reference) (HTTPS-only, MI required, diagnostics enabled) for governance.
- **No chaos/load testing** (Azure Chaos Studio / Azure Load Testing) to validate scale rules and resilience before the enterprise pitch.

### Performance Efficiency

- ✅ HTTP-concurrency autoscaling configured.
- **Capacity plan + load test** missing — run Azure Load Testing to validate the concurrency=50 threshold and right-size min/max replicas.
- **Premium ingress** not needed yet (only for high-throughput/latency-sensitive). Revisit if p95 latency suffers under concurrency.
- **Custom scale metrics:** the dialler/worker paths could scale on **Service Bus queue length** (KEDA) rather than HTTP — tie into the Service Bus review.

---

## Prioritized actions

| # | Action | Pillar | Effort | Cost | Notes |
|---|--------|--------|--------|------|-------|
| **P0** | Add startup probe to api; add liveness+readiness+startup to **web** | Reliability | Low | $0 | Pure Bicep; web currently has none |
| **P0** | `minReplicas: 2` (prod) for api & web | Reliability | Low | $ | Removes rollout/zone single-point; keep DEV at 1 |
| **P1** | Enable **zone redundancy** on the CAE | Reliability | Med | $ | Set at env (re)creation; pair with ≥3 replicas |
| **P1** | Enable **managed OpenTelemetry agent** on the CAE | Op-Ex | Low | $ | Standardized telemetry, no app change |
| **P1** | Add CAE **diagnostic settings** + apply Container Apps **Azure Policies** | Security/Op-Ex | Low | $0 | Governance + audit |
| **P1** | Enable **Defender for Containers** (ACR scanning) | Security | Low | $ | Coordinated with ACR review |
| **P2** | Multiple-revision mode + traffic splitting for blue/green | Op-Ex | Med | $0 | Safer rollouts/rollback |
| **P2** | Load test (Azure Load Testing) → right-size min/max + concurrency | Perf | Med | $ | Validate before prod |
| **P2** | Raise `maxReplicas` for prod headroom | Perf | Low | $ | After load test |
| **Deferred** | Internal API ingress + App Gateway/Front Door WAF; private endpoints; VNet injection; disable public access; mTLS | Security | High | $$$ | VNet track — until a real client |

**Quickest wins (one small Bicep PR):** P0 probes + per-env `minReplicas` + CAE diagnostic settings + managed OTel agent. No app changes, no destructive recreate (except zone redundancy, which is best folded into the next env rebuild).

---

## Sources
- [WAF service guide — Azure Container Apps](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-container-apps)
- [Reliability in Azure Container Apps](https://learn.microsoft.com/en-us/azure/reliability/reliability-container-apps)
- [Health probes in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/health-probes)
- [Managed identities](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity) · [Security overview](https://learn.microsoft.com/en-us/azure/container-apps/security) · [Workload profiles](https://learn.microsoft.com/en-us/azure/container-apps/workload-profiles-overview)
- [Container Apps Azure Policy reference](https://learn.microsoft.com/en-us/azure/container-apps/policy-reference)
