# Infrastructure Design — Konnexa

## Overview

Terraform-managed Azure infrastructure. Reusable modules live in `shared-workflows`;
environment-specific configurations live in a dedicated `konnexa-infra` repo.

## Repos

| Repo | Purpose | Access |
|---|---|---|
| `subhash16921/konnexa` | App code + CI/CD workflows + Terraform environment configs | All developers |
| `subhash16921/shared-workflows` | Reusable GitHub Actions templates + Terraform modules | Read for all, write for platform engineers |

Terraform environment configs (`infra/`) live in the `konnexa` repo alongside app code.
This avoids repo context-switching when an infra change is needed alongside a feature.
Reusable Terraform modules stay in `shared-workflows` so they can be versioned and shared
across future products.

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
| `shared-workflows` | Read | Write | Read |

### CODEOWNERS for infra changes in `konnexa`

Even though all developers can access the repo, infra changes require platform engineer
approval via CODEOWNERS:

```
# konnexa — CODEOWNERS
infra/                     @subhash16921/platform-engineers
infra/environments/prd/**  @subhash16921/platform-engineers @subhash16921/leads
```

## Azure Subscriptions

| Subscription | ID | Purpose |
|---|---|---|
| `AZ-SUB-KONNEXA-DEV` | `74e375ce-88a0-48ce-aac2-d804d22eb3f4` | DEV workloads + DEV ACR + DEV TF state |
| `AZ-SUB-KONNEXA-SVT` | `f12dd743-3f61-4bdd-89ba-b8fc163af107` | SVT workloads + SVT ACR + SVT TF state |
| `AZ-SUB-KONNEXA-PRD` | `88dfa5ae-acc2-4a89-be06-5040ea3d0cb5` | PRD workloads + PRD ACR + PRD TF state |

Each subscription is fully self-contained. This matches the branching strategy where each
environment builds and stores its own image independently — no cross-subscription image
promotion, no shared registry.

## Terraform Backend

One storage account per subscription — state is isolated within its own subscription
boundary so each environment's access controls naturally protect its own state.

| Environment | Subscription | Resource Group | Storage Account | Container | Key |
|---|---|---|---|---|---|
| DEV | `AZ-SUB-KONNEXA-DEV` | `AZ-RG-TFSTATE-KONNEXA-DEV` | `aztfstknxdev` | `tfstate` | `konnexa.tfstate` |
| SVT | `AZ-SUB-KONNEXA-SVT` | `AZ-RG-TFSTATE-KONNEXA-SVT` | `aztfstknxsvt` | `tfstate` | `konnexa.tfstate` |
| PRD | `AZ-SUB-KONNEXA-PRD` | `AZ-RG-TFSTATE-KONNEXA-PRD` | `aztfstknxprd` | `tfstate` | `konnexa.tfstate` |

### Bootstrap (run once per subscription before any Terraform)

`konnexa-infra/bootstrap/bootstrap.sh` — creates the resource group, storage account,
and container in each subscription. Must be run manually with `az login` before pipelines
can use the backend.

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
| Container Registry | `konnexaacr{env}` (lowercase, no hyphens) | `konnexaacrdev` |
| Container App Environment | `AZ-CAE-KONNEXA-{ENV}` | `AZ-CAE-KONNEXA-DEV` |
| Container App | `AZ-CA-KONNEXA-{APP}-{ENV}` | `AZ-CA-KONNEXA-API-DEV` |
| Key Vault | `AZ-KV-KONNEXA-{ENV}` | `AZ-KV-KONNEXA-DEV` |
| PostgreSQL | `AZ-PG-KONNEXA-{ENV}` | `AZ-PG-KONNEXA-DEV` |
| Redis | `AZ-REDIS-KONNEXA-{ENV}` | `AZ-REDIS-KONNEXA-DEV` |
| Service Bus | `AZ-SB-KONNEXA-{ENV}` | `AZ-SB-KONNEXA-DEV` |
| Storage account (tf state) | `aztfstknx{env}` | `aztfstknxdev` |

## Container Registry

One ACR per subscription — each environment builds and stores its own image independently.
This aligns with the branching strategy: feature branches raise separate PRs against DEV,
SVT, and main, so each environment runs its own CI build and pushes to its own registry.

| Environment | ACR Name | Login Server |
|---|---|---|
| DEV | `konnexaacrdev` | `konnexaacrdev.azurecr.io` |
| SVT | `konnexaacrsvt` | `konnexaacrsvt.azurecr.io` |
| PRD | `konnexaacrprd` | `konnexaacrprd.azurecr.io` |

Each ACR lives in its own subscription. The CI service principal for each environment
(`AZ-SP-DEVOPS-KONNEXA-DEV/SVT/PRD`) already has Contributor on its own subscription,
which covers `AcrPush`. No cross-subscription access needed.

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

## konnexa Repo — infra/ Structure

```
konnexa/
  apps/
    api/
    web/
  infra/
    bootstrap/
      bootstrap.sh        ← creates tfstate storage account (run once, manually)
    environments/
      dev/
        main.tf           ← calls shared modules, wires outputs
        variables.tf
        terraform.tfvars  ← dev-specific values
        backend.tf        ← points to aztfstknxdev
      svt/
        ...
      prd/
        ...
  .github/
    workflows/
      pr-validate.yml     ← existing: lint + test on PR
      ci.yml              ← existing: Docker build + push on merge
      cd.yml              ← existing: deploy on CI success
      terraform.yml       ← new: tf plan on PR, tf apply on merge
  CODEOWNERS              ← infra/ requires platform-engineers approval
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

1. Create GitHub Teams (`developers`, `platform-engineers`, `leads`) and apply access matrix
2. Add `CODEOWNERS` file to `konnexa` repo (`infra/` → platform-engineers approval)
3. Write `infra/bootstrap/bootstrap.sh` — run once per subscription to create TF state storage account
   - `aztfstknxdev` in `AZ-SUB-KONNEXA-DEV`
   - `aztfstknxsvt` in `AZ-SUB-KONNEXA-SVT`
   - `aztfstknxprd` in `AZ-SUB-KONNEXA-PRD`
4. Write Terraform modules in `shared-workflows/terraform/modules/`
   - Start with: `acr`, `container-app-env`, `container-app`
5. Write `konnexa-infra/environments/dev/` end to end
6. Write `konnexa-infra/.github/workflows/terraform.yml`
7. Tag `shared-workflows` at `v1.0.0` once modules are ready
8. Run bootstrap for DEV, then `terraform apply` for DEV first
