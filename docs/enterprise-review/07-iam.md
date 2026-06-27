# Enterprise Review 07 — Managed Identity / IAM

Scope: the runtime user-assigned identity (`id-konnexa-{env}`, `infra/modules/identity.bicep`)
and its role assignments, plus the **GitHub Actions deploy service principals**.
Graded against [Azure RBAC best practices](https://learn.microsoft.com/en-us/azure/role-based-access-control/best-practices)
and [managed identity best practices](https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations).

---

## Current state

| Aspect | Current |
|---|---|
| Runtime identity | **User-assigned** MI `id-konnexa-{env}` ✅ (recommended type) |
| Shared by | **api + web + migrate job** all use the **same** identity |
| Runtime roles | **AcrPull** (ACR) ✅, **Key Vault Secrets Officer** (KV, read+write) |
| CI auth | **GitHub OIDC federation** ✅ (no stored CI secret) |
| Deploy SP roles | **Custom role "Konnexa Infra Deployer"** + **Contributor at *subscription* scope** (per [[project-iam-decision]]) |
| Identity lifecycle | decoupled from resources ✅ (survived the CAE/PG recreate scenarios) |

**Already strong:** user-assigned MI (the recommended type, lifecycle decoupled from compute), **OIDC** for CI (passwordless), **passwordless app→ACR/KV**, role assignments in IaC.

---

## Findings

### Security — least privilege (top area)
1. **Deploy SP has `Contributor` at subscription scope.** This is the classic CI over-privilege the guidance calls out verbatim: *"A deployment pipeline for a web app does not need Contributor on the entire subscription."* The custom role was meant to scope this down, but assigning Contributor **alongside** it makes the custom role moot. **Action:** drop Contributor; rely on a tightly-scoped custom role (RG + Container Apps + ACR push + KV secret-set + DB ops). Note the SP also needs **`Microsoft.Authorization/roleAssignments/write`** (it creates the AcrPull/Secrets-Officer assignments) — keep that narrowly scoped, ideally to the resource group. **P1 — high-value.**
2. **Runtime identity has Secrets *Officer*** (full secret management) when it mostly needs **read** + a narrow **write** (the `twilio-subaccount-*` tokens). Recurring with the Key Vault review. **P2.**
3. **One identity shared by api + web + migrate.** Web needs no KV secrets; the migrate job needs only **read** (DB url); only the api needs **write**. Sharing one identity gives web + migrate write access they don't use → wider blast radius. **Action:** per-workload identities (api = write, web/migrate = read-only/none). **P2.**
4. ✅ OIDC (no stored CI credentials), ✅ admin/keyless app auth.
5. **No PIM/JIT for human admin access**; confirm **≤3 subscription owners**. **P2 (governance).**

### Operational Excellence
1. **Custom deploy role should be in IaC** (version-controlled), not a manually-created definition (id `586dca92`). **P2.**
2. ✅ Role assignments for the runtime identity are already in Bicep.
3. **Separation of duties:** the deploy SP both deploys infra *and* writes role assignments — privileged. Consider splitting infra-deploy from identity/role administration. **P2.**

### Reliability
- ✅ User-assigned identity's decoupled lifecycle is a genuine strength here — it's why ACR pull + KV access survived recreating the Container Apps Environment and (planned) Postgres.

### Cross-cutting — the passwordless build-out
The DB / Redis / Service Bus reviews all recommend replacing stored secrets with **managed-identity + RBAC**. When those land, **this runtime identity gains new data-plane roles**: a **Postgres Entra DB login**, **Redis Data** access, **Service Bus Data Sender/Receiver**. Plan the IAM model to grow accordingly — and keep each grant least-privilege (e.g. Service Bus *Sender* on the API, *Receiver* on the worker; not Data Owner).

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | Remove **Contributor at subscription scope** from deploy SPs; rely on a scoped custom role (+ narrowly-scoped roleAssignments/write) | Security | Med | all |
| **P2** | Runtime identity → **least privilege** (read-only where possible; isolate the subaccount-token write) | Security | Med | all |
| **P2** | **Per-workload identities** (api / web / migrate) instead of one shared | Security | Med | all |
| **P2** | Custom deploy role **in IaC**; separation of duties; **PIM/JIT** for admins; ≤3 owners | Op-Ex/Security | Med | all |
| **Plan** | Add **Postgres/Redis/Service Bus data-plane roles** to the identity as passwordless auth lands (least-privilege each) | Security | — | with those items |

**Quickest win:** drop **Contributor** from the deploy SPs (rely on the scoped custom role) — single biggest blast-radius reduction. The runtime-side model is already largely right (user-assigned MI, OIDC, keyless app auth); refinements are role-scope tightening and per-workload separation.

---

## Sources
- [Best practices for Azure RBAC](https://learn.microsoft.com/en-us/azure/role-based-access-control/best-practices)
- [Managed identity best-practice recommendations](https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations)
- [Azure identity & access security best practices](https://learn.microsoft.com/en-us/azure/security/fundamentals/identity-management-best-practices)
