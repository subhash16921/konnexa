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
| `AZ-SUB-KONNEXA-DEV` | `74e375ce-88a0-48ce-aac2-d804d22eb3f4` | DEV workloads |
| `AZ-SUB-KONNEXA-SVT` | `f12dd743-3f61-4bdd-89ba-b8fc163af107` | SVT workloads |
| `AZ-SUB-KONNEXA-PRD` | `88dfa5ae-acc2-4a89-be06-5040ea3d0cb5` | PRD workloads + shared ACR |

## Terraform Backend

One storage account per subscription — each environment's state is isolated within its own
subscription boundary, so PRD-level RBAC automatically protects PRD state.

| Environment | Resource Group | Storage Account | Container | Key |
|---|---|---|---|---|
| DEV | `AZ-RG-TFSTATE-KONNEXA-DEV` | `aztfstknxdev` | `tfstate` | `konnexa.tfstate` |
| SVT | `AZ-RG-TFSTATE-KONNEXA-SVT` | `aztfstknxsvt` | `tfstate` | `konnexa.tfstate` |
| PRD | `AZ-RG-TFSTATE-KONNEXA-PRD` | `aztfstknxprd` | `tfstate` | `konnexa.tfstate` |

### Bootstrap (run once per subscription before any Terraform)

`konnexa-infra/bootstrap/bootstrap.sh` — creates the resource group, storage account,
and container. Must be run manually with `az login` before pipelines can use the backend.

### Backend config example (dev)

```hcl
terraform {
  backend "azurerm" {
    resource_group_name  = "AZ-RG-TFSTATE-KONNEXA-DEV"
    storage_account_name = "aztfstknxdev"
    container_name       = "tfstate"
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

ACR lives in `AZ-SUB-KONNEXA-PRD` (most stable subscription) and is shared across all
environments. All three CI service principals need `AcrPush` on it cross-subscription.

```
AZ-ACR-KONNEXA   →   konnexaacr.azurecr.io
```

RBAC on ACR:
- `AZ-SP-DEVOPS-KONNEXA-DEV` → `AcrPush`
- `AZ-SP-DEVOPS-KONNEXA-SVT` → `AcrPush`
- `AZ-SP-DEVOPS-KONNEXA-PRD` → `AcrPush`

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

1. Create `subhash16921/konnexa-infra` repo (private)
2. Create GitHub Teams (`developers`, `platform-engineers`, `leads`) and apply access matrix
3. Write `bootstrap.sh` for each environment
4. Write Terraform modules in `shared-workflows/terraform/modules/`
   - Start with: `acr`, `container-app-env`, `container-app`
5. Write `konnexa-infra/environments/dev/` end to end
6. Write `konnexa-infra/.github/workflows/terraform.yml`
7. Tag `shared-workflows` at `v1.0.0` once modules are ready
8. Run bootstrap for DEV, run `terraform apply` for first time
