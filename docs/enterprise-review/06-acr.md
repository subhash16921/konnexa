# Enterprise Review 06 — Azure Container Registry + image supply chain

Scope: `infra/modules/containerRegistry.bicep` + the image lifecycle (CI builds &
pushes; Container Apps pull via managed identity). Graded against
[Defender for container registries](https://learn.microsoft.com/en-us/azure/defender-for-cloud/defender-for-container-registries-introduction)
and [container image security](https://learn.microsoft.com/en-us/azure/container-instances/container-instances-image-security).

> Private endpoint for ACR (requires **Premium**) is **deferred** to the security
> track ([[project-security-hardening-deferred]]).

---

## Current state (as built)

| Aspect | Current |
|---|---|
| SKU | **Basic** |
| Admin user | **Disabled** ✅ |
| Pull auth | **AcrPull via managed identity** ✅ (no stored creds) |
| Registries | `konnexaacr{dev,svt,prd}` — **per-env** ✅ |
| Tags | dated + numbered, e.g. `20260627_DEV.100` (effectively immutable) ✅ |
| Scanning | **none** (Defender for Containers not enabled) |
| Retention | **none** — tags accumulate (already `.79 → .100+`) |
| Signing | **none** |

**Already strong:** private registry, **admin disabled**, **MI-based AcrPull** (passwordless), per-env registries, immutable-style dated tags, deploy pipeline owns image rollout.

---

## Findings

### Security — supply chain (top area)
1. **No vulnerability scanning.** Enable **Microsoft Defender for Containers** → scans images on push, on import, and any pulled in the last 30 days (weekly rescans), with severity + remediation. **Works on Basic.** This is the **same Defender plan** recommended in the Postgres / Container Apps reviews — one enablement covers DBs + registries + container runtime. **P1.**
2. **No CI scan gate.** Best practice: scan in CI **before push** (Trivy / Defender) and **fail on critical CVEs** — catch issues pre-registry. **P1/P2.**
3. **No image signing/verification.** Enterprise supply-chain maturity: sign images (**Notation / cosign**) and verify at deploy. **P2 (advanced).**
4. ✅ Admin disabled + MI pull — already least-privilege on auth.
5. **Lean/hardened base images** (cross-ref Container Apps review) — minimize attack surface (Alpine / Chiselled).
6. Private endpoint (Premium) — **deferred** (security track).

### Operational Excellence / Cost
1. **No retention/cleanup → tags pile up** (storage cost + clutter; we're already 20+ deep). On **Basic** there's no built-in retention policy — run a **scheduled `acr purge` ACR Task** (delete untagged manifests + tags older than N days). On **Premium**, use the native **retention policy**. **P1 (hygiene/cost).**
2. **Deploy by tag, not digest.** Pinning deploys to an **image digest** gives byte-exact reproducibility and immutability guarantees. **P2.**
3. **No registry diagnostics.** Send push/pull/delete events to **Log Analytics**. **P2.**
4. **Base-image auto-rebuild** (ACR Tasks) to rebuild when the base image is patched — advanced supply-chain hygiene. **P2.**

### Reliability
1. **Basic = no geo-replication.** For multi-region PRD / DR, **Premium geo-replication** (also reduces pull latency). **P2 (PRD, when multi-region).**
2. Registry availability is otherwise managed; single-region is acceptable now.

### Performance
- Geo-replication (Premium) cuts cross-region pull latency. **Artifact streaming** on Container Apps speeds cold starts (cross-ref #1). Single-region today → N/A.

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | Enable **Defender for Containers** (registry scanning) | Security | Low | all |
| **P1** | **Image retention/cleanup** — scheduled `acr purge` (Basic) / retention policy (Premium) | Op-Ex/Cost | Low-Med | all |
| **P1/P2** | **CI scan gate** before push (fail on critical CVEs) | Security | Med | all |
| **P2** | Deploy by **digest**; registry **diagnostics → Log Analytics**; lean base images | Op-Ex/Security | Low-Med | all |
| **P2** | **Image signing** (Notation/cosign) + verify at deploy | Security | High | PRD |
| **P2** | **Premium + geo-replication** for multi-region DR | Reliability | High | PRD |
| **Deferred** | Private endpoint (needs Premium) | Security | High | security track |

**Quickest wins:** turn on **Defender for Containers** (one plan, also covers Postgres + Container Apps) and a **scheduled `acr purge`** to stop tag/storage accumulation. ACR's auth model is already enterprise-grade (admin off, MI pull); the gaps are **scanning, retention, and signing**.

---

## Sources
- [Defender for container registries](https://learn.microsoft.com/en-us/azure/defender-for-cloud/defender-for-container-registries-introduction)
- [Scan registry images with Defender](https://learn.microsoft.com/en-us/azure/container-registry/scan-images-defender)
- [Defender for Containers](https://learn.microsoft.com/en-us/azure/defender-for-cloud/defender-for-containers-introduction)
- [Container image security considerations](https://learn.microsoft.com/en-us/azure/container-instances/container-instances-image-security)
