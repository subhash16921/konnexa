# Infrastructure Design — Konnexa

## Overview

Terraform-managed Azure infrastructure. Reusable modules live in `shared-workflows`;
environment-specific configurations live in a dedicated `konnexa-infra` repo.

## Repos

| Repo | Purpose | Access |
|---|---|---|
| `subhash16921/konnexa` | App code + CI/CD caller workflows | All developers |
| `subhash16921/konnexa-infra` | Terraform environment configs | Platform engineers only |
| `subhash16921/shared-workflows` | Reusable GitHub Actions + Terraform modules | Read for all, write for platform engineers |

## GitHub Teams & Access Matrix

### Teams to create in `subhash16921` org

| Team | Members |
|---|---|
| `developers` | App engineers |
| `platform-engineers` | Infra / DevOps engineers |
| `leads` | Tech leads, senior engineers |

### Repository access

| Repo | `developers` | `platform-engineers` | `leads` |
|---|---|---|---|
| `konnexa` | Write | Write | Write |
| `konnexa-infra` | No access | Write | Read |
| `shared-workflows` | Read | Write | Read |

### Branch protection on `konnexa-infra`

- `main` — require PR, CODEOWNERS approval, no direct push
- PRD environment changes require `leads` + `platform-engineers` to approve

## Azure Subscriptions

| Subscription | ID | Purpose |
|---|---|---|
| `AZ-SUB-KONNEXA-MGMT` | TBD (create next session) | Shared platform: ACR + Terraform state |
| `AZ-SUB-KONNEXA-DEV` | `74e375ce-88a0-48ce-aac2-d804d22eb3f4` | DEV workloads only |
| `AZ-SUB-KONNEXA-SVT` | `f12dd743-3f61-4bdd-89ba-b8fc163af107` | SVT workloads only |
| `AZ-SUB-KONNEXA-PRD` | `88dfa5ae-acc2-4a89-be06-5040ea3d0cb5` | PRD workloads only |

`AZ-SUB-KONNEXA-MGMT` is the **management subscription** (Microsoft CAF pattern) — it holds
shared platform resources that outlive any individual environment. If a workload subscription
is deleted, ACR and Terraform state are unaffected.

Access to MGMT subscription: `platform-engineers` only. DEV/SVT/PRD engineers have no access.

## Terraform Backend

All state lives in `AZ-SUB-KONNEXA-MGMT` in a single storage account with separate
containers per environment. Centralised access control, one place to audit.

| Component | Value |
|---|---|
| Subscription | `AZ-SUB-KONNEXA-MGMT` |
| Resource group | `AZ-RG-TFSTATE-KONNEXA` |
| Storage account | `aztfstknxmgmt` |
| Container (DEV state) | `tfstate-dev` |
| Container (SVT state) | `tfstate-svt` |
| Container (PRD state) | `tfstate-prd` |

| Environment | Key |
|---|---|
| DEV | `konnexa.tfstate` (in `tfstate-dev` container) |
| SVT | `konnexa.tfstate` (in `tfstate-svt` container) |
| PRD | `konnexa.tfstate` (in `tfstate-prd` container) |

### Bootstrap (run once per subscription before any Terraform)

`konnexa-infra/bootstrap/bootstrap.sh` — creates the resource group, storage account,
and container. Must be run manually with `az login` before pipelines can use the backend.

### Backend config example (dev)

```hcl
terraform {
  backend "azurerm" {
    resource_group_name  = "AZ-RG-TFSTATE-KONNEXA"
    storage_account_name = "aztfstknxmgmt"
    container_name       = "tfstate-dev"
    key                  = "konnexa.tfstate"
  }
}
```

## Resource Naming Convention

Pattern: `AZ-{TYPE}-KONNEXA-{ENV}` (uppercase, hyphens)
Exception: storage accounts — lowercase alphanumeric only, max 24 chars

| Resource | Pattern | DEV example |
|---|---|---|
| Resource group | `AZ-RG-{PURPOSE}-KONNEXA-{ENV}` | `AZ-RG-KONNEXA-DEV` |
| Container Registry | `AZ-ACR-KONNEXA` (shared, no env suffix) | `AZ-ACR-KONNEXA` |
| Container App Environment | `AZ-CAE-KONNEXA-{ENV}` | `AZ-CAE-KONNEXA-DEV` |
| Container App | `AZ-CA-KONNEXA-{APP}-{ENV}` | `AZ-CA-KONNEXA-API-DEV` |
| Key Vault | `AZ-KV-KONNEXA-{ENV}` | `AZ-KV-KONNEXA-DEV` |
| PostgreSQL | `AZ-PG-KONNEXA-{ENV}` | `AZ-PG-KONNEXA-DEV` |
| Redis | `AZ-REDIS-KONNEXA-{ENV}` | `AZ-REDIS-KONNEXA-DEV` |
| Service Bus | `AZ-SB-KONNEXA-{ENV}` | `AZ-SB-KONNEXA-DEV` |
| Storage account (tf state) | `aztfstknx{env}` | `aztfstknxdev` |

## Container Registry

ACR lives in `AZ-SUB-KONNEXA-MGMT` — shared across all environments, neutral home not
tied to any workload subscription lifecycle.

```
AZ-ACR-KONNEXA   →   konnexaacr.azurecr.io
```

RBAC on ACR (all cross-subscription from workload subs to MGMT):
- `AZ-SP-DEVOPS-KONNEXA-DEV` → `AcrPush`
- `AZ-SP-DEVOPS-KONNEXA-SVT` → `AcrPush`
- `AZ-SP-DEVOPS-KONNEXA-PRD` → `AcrPush`

A 4th App Registration `AZ-SP-DEVOPS-KONNEXA-MGMT` will be needed for the Terraform
pipeline to manage resources in the MGMT subscription (create/update ACR, storage account).

## Terraform Module Structure

Modules live in `shared-workflows/terraform/modules/` and are consumed by `konnexa-infra`
via git source with pinned tags.

```
shared-workflows/
  terraform/
    modules/
      acr/               ← Azure Container Registry
      container-app-env/ ← Container App Environment (one per env)
      container-app/     ← individual Container App (api, web)
      keyvault/          ← Key Vault + access policies
      postgres/          ← Azure Database for PostgreSQL
      redis/             ← Azure Managed Redis
      servicebus/        ← Azure Service Bus + queue
```

### Consuming a module (pinned to tag)

```hcl
module "acr" {
  source = "github.com/subhash16921/shared-workflows//terraform/modules/acr?ref=v1.0.0"

  name                = "konnexaacr"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
}
```

## konnexa-infra Repo Structure

```
konnexa-infra/
  bootstrap/
    bootstrap.sh          ← creates tfstate storage account (run once, manually)
  environments/
    dev/
      main.tf             ← calls shared modules, wires outputs
      variables.tf
      terraform.tfvars    ← dev-specific values
      backend.tf          ← points to aztfstknxdev
    svt/
      ...
    prd/
      ...
  .github/
    workflows/
      terraform.yml       ← plan on PR, apply on merge to DEV/SVT/main
  CODEOWNERS
```

## GitHub Actions — terraform.yml

```
PR → DEV/SVT/main    →  terraform fmt check + validate + plan (posted as PR comment)
Merge → DEV          →  terraform apply (DEV environment)
Merge → SVT          →  terraform apply (SVT environment)
Merge → main         →  terraform apply (PRD environment, requires lead approval)
```

Uses the same OIDC service principals already configured:
- `AZ-SP-DEVOPS-KONNEXA-DEV` for DEV apply
- `AZ-SP-DEVOPS-KONNEXA-SVT` for SVT apply
- `AZ-SP-DEVOPS-KONNEXA-PRD` for PRD apply

## Separation of Concerns

| Concern | Tool | Repo |
|---|---|---|
| Infrastructure (create/destroy resources) | Terraform | `konnexa-infra` |
| Image build + push | GitHub Actions `ci.yml` | `konnexa` |
| Image deployment (update container tag) | GitHub Actions `cd.yml` | `konnexa` |

Terraform creates the Container Apps. `cd.yml` updates the running image tag on each
release. Neither steps on the other's toes.

## What To Do Next Session

1. Create `AZ-SUB-KONNEXA-MGMT` subscription in Azure portal
2. Create `AZ-SP-DEVOPS-KONNEXA-MGMT` App Registration + federated credential + Contributor RBAC on MGMT subscription
3. Create `subhash16921/konnexa-infra` repo (private)
4. Create GitHub Teams (`developers`, `platform-engineers`, `leads`) and apply access matrix
5. Write `bootstrap.sh` — creates `AZ-RG-TFSTATE-KONNEXA` + `aztfstknxmgmt` + 3 containers in MGMT subscription
6. Write Terraform modules in `shared-workflows/terraform/modules/`
   - Start with: `acr`, `container-app-env`, `container-app`
7. Write `konnexa-infra/environments/dev/` end to end
8. Write `konnexa-infra/.github/workflows/terraform.yml`
9. Tag `shared-workflows` at `v1.0.0` once modules are ready
10. Run bootstrap, then `terraform apply` for DEV first
