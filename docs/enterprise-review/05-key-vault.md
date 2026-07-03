# Enterprise Review 05 — Azure Key Vault

Scope: `infra/modules/keyVault.bicep` + how the app accesses secrets (Container Apps
`secretRef` resolution + `app/core/keyvault.py` via `DefaultAzureCredential`).
Graded against [Secure your Key Vault](https://learn.microsoft.com/en-us/azure/key-vault/general/secure-key-vault),
[recovery/purge protection](https://learn.microsoft.com/en-us/azure/key-vault/general/key-vault-recovery),
and [Key Vault Azure Policy](https://learn.microsoft.com/en-us/azure/key-vault/policy-reference).

> Private endpoint / disabling public network access is **deferred** to the
> security track ([[project-security-hardening-deferred]]).

---

## Current state (as built)

| Aspect | Current |
|---|---|
| SKU / model | Standard, **RBAC authorization** ✅ (not legacy access policies) |
| Soft delete | **Enabled, 7-day retention** |
| Purge protection | **Not enabled** |
| Network | public access **Enabled** (deferred) |
| Deploy flags | `enabledForDeployment` / `forTemplateDeployment` **false** ✅ |
| App access | **managed identity** (UAMI) ✅ — `DefaultAzureCredential`; Container Apps resolve `secretRef`s via MI |
| App role | **Key Vault Secrets Officer** (read + write) |
| Per-env vaults | `kv-konnexa-{dev,svt,prd}` — **separate vault per env** ✅ |

**Already strong (this is the best-aligned component on access):** RBAC mode, **passwordless managed-identity access**, separate vault per environment, soft delete on, deployment access disabled, secrets not in the repo.

---

## Findings by WAF pillar

### Reliability / Data protection
1. **Purge protection not enabled.** Soft delete alone can be bypassed by a purge; **purge protection** blocks deletion even by admins/Microsoft during the retention window. Standard: **enable for SVT/PRD**. ⚠️ It's **irreversible** (cannot be disabled once on), so leave **DEV** without it so the env stays tear-down-able. **P1.**
2. **Soft-delete retention = 7 days** (default/recommended is **90**). Bump to **90 for PRD** (compliance/recovery). **P1.**

### Security
1. **No diagnostic/audit logging.** Key Vault should log **who read/wrote which secret** (`AuditEvent`) to **Log Analytics** — essential for an enterprise audit trail. Not configured. **P1 (cheap, high-value).**
2. **App identity has Secrets *Officer*** (full secret management incl. delete/purge). It only needs **read** (secretRefs) + **write** (the per-org `twilio-subaccount-*` tokens). Key Vault's built-in roles are coarse (no "read + set, no delete"), so Officer is the practical write role — but least-privilege would **keep the runtime app read-only (Secrets User)** and move the subaccount-token **write to a separate provisioning path/identity**. **P2 (refinement).**
3. **No secret rotation.** Stored secrets (Postgres admin pwd, Twilio creds, Redis key, SB connection string) are static. Standard: **automated rotation** (Event Grid + rotation function) or scheduled. **Bigger win:** many of these secrets can be **eliminated** by managed-identity auth (see Postgres/Redis/Service Bus reviews) — shrinking the rotation surface. **P1/P2.**
4. **Admin access model.** Human/operator access should be **JIT via PIM**, not standing role assignments. **P2 (governance).**
5. Private endpoint / disable public access — **deferred** (security track).

### Cost
- Negligible (per-operation). No action.

### Operational Excellence
- ✅ IaC, RBAC, per-env vaults.
- Add **diagnostic settings** (above) and the **Key Vault Azure Policies** (purge protection should be enabled, soft delete enabled, RBAC enabled, private endpoint) for governance.

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | **Diagnostic settings (AuditEvent) → Log Analytics** | Security/Op-Ex | Low | all |
| **P1** | **Enable purge protection** (⚠️ irreversible) + **90-day** soft-delete retention | Reliability | Low | **SVT/PRD only** |
| **P1** | Secret **rotation** strategy — and reduce stored secrets via managed-identity auth (DB/Redis/SB) | Security | Med | all |
| **P2** | Least-privilege: runtime app **read-only**, separate write path for subaccount tokens | Security | Med | all |
| **P2** | **PIM/JIT** for human admin access; apply Key Vault Azure Policies | Op-Ex | Low | PRD |
| **Deferred** | Private endpoint, disable public access | Security | High | security track |

**Quickest wins:** turn on **diagnostic/audit logging** (all envs) and **purge protection + 90-day retention** (SVT/PRD only — irreversible, so not DEV). Key Vault's access model is already enterprise-grade; the gaps are recoverability, audit, and rotation.

---

## Sources
- [Secure your Key Vault](https://learn.microsoft.com/en-us/azure/key-vault/general/secure-key-vault)
- [Key Vault recovery / purge protection](https://learn.microsoft.com/en-us/azure/key-vault/general/key-vault-recovery)
- [Soft-delete overview](https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview)
- [Key Vault Azure Policy reference](https://learn.microsoft.com/en-us/azure/key-vault/policy-reference)
