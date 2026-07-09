# CI/CD Design — Konnexa

## Overview

Three-workflow pipeline split across two repos. Reusable templates live in a shared
org repo; konnexa has thin caller workflows that orchestrate them.

## Repos

| Repo | Purpose |
|---|---|
| `subhash16921/konnexa` | Product code + caller workflows |
| `subhash16921/shared-workflows` | Reusable workflow templates + scripts |

## Branch → Environment Mapping

| Branch | Environment | Azure Subscription |
|---|---|---|
| `features/*` | — (no deploy) | — |
| `DEV` | DEV | `AZURE_SUBSCRIPTION_ID` (DEV GitHub Environment) |
| `SVT` | SVT | `AZURE_SUBSCRIPTION_ID` (SVT GitHub Environment) |
| `main` | PRD | `AZURE_SUBSCRIPTION_ID` (PRD GitHub Environment) |

## Promotion Flow

Feature branches always raise **separate PRs** directly against DEV, SVT, and main.
DEV and SVT are never promoted into each other — each environment only receives code
from feature branches. Each environment builds and pushes to its own ACR independently.

```
main  (source of truth)
  │
  └── features/ID-<n>_xxx  (created from main)
        │
        ├── PR → DEV ──merge──▶ CI (builds → DEV ACR) ──▶ CD (deploys to DEV)
        │                         test in DEV, if ok ↓
        ├── PR → SVT ──merge──▶ CI (builds → SVT ACR) ──▶ CD (deploys to SVT)
        │                         test in SVT, if ok ↓
        └── PR → main ──merge──▶ CI (builds → PRD ACR) ──▶ CD (deploys to PRD)
```

Two developers can merge different features to DEV simultaneously — SVT and main are
unaffected until each developer explicitly raises a PR against those branches.

## Workflow Files

### konnexa repo — `.github/workflows/`

#### `pr-validate.yml`
- **Trigger:** `pull_request` targeting `DEV`, `SVT`, or `main`
- **What it does:** Detects which folders changed (dorny/paths-filter), then conditionally runs lint+test only on changed services
- **Path filtering:** YES — dorny/paths-filter v3
  - `apps/api/**` → calls `_validate-python.yml` (ruff + pytest)
  - `apps/web/**` → calls `_validate-nextjs.yml` (eslint + tsc)
- **No Docker build** — validation only

#### `ci.yml`
- **Trigger:** `push` to `DEV`, `SVT`, or `main`
- **What it does:** Always builds ALL containers regardless of what changed (full rebuild)
- **Jobs:**
  1. `prepare` — resolves environment name + generates build tag
  2. `build-api` — calls `_build-api.yml` (docker build + push to ACR)
  3. `build-web` — calls `_build-web.yml` (docker build + push to ACR)
  4. `apply-build-tag` — equivalent of Azure DevOps `Apply_branching` job:
     - Checks out `shared-workflows` to access scripts
     - Runs `publish-branch-tag.sh` → applies `ENV-latest` tag
     - Runs `generate-build-manifest.sh` → writes `build-manifest.json`
     - Uploads `build-manifest.json` as artifact for CD

#### `cd.yml`
- **Trigger:** `workflow_run` on `CI — Build & Push` completed + branch `DEV/SVT/main`
- **Gate:** Only runs if CI `conclusion == 'success'`
- **What it does:**
  1. `download-manifest` — downloads `build-manifest.json` artifact from CI run, resolves environment
  2. `deploy-api` — calls `_deploy-container-app.yml` with API image + env
  3. `deploy-web` — calls `_deploy-container-app.yml` with web image + env

### shared-workflows repo — `.github/workflows/`

```
validation/
  _validate-python.yml    — inputs: working-directory, python-version
                            services: postgres:16
                            steps: checkout, setup-python, pip install -e .[dev], ruff check, pytest

  _validate-nextjs.yml    — inputs: working-directory, node-version
                            steps: checkout, setup-node, npm ci, eslint, tsc --noEmit

ci/
  _build-api.yml          — inputs: image-name, acr-name, working-directory, build-tag
                            steps: checkout, az login (OIDC), acr login, docker build, docker push

  _build-web.yml          — same as _build-api.yml (separate file for independent versioning)

cd/
  _deploy-container-app.yml — inputs: environment, app-name, image-tag, resource-group
                               steps: az login (OIDC), az containerapp update, verify deployed image
```

### shared-workflows repo — `scripts/`

| Script | Purpose |
|---|---|
| `resolve-environment.sh` | Maps branch (DEV/SVT/main) → env label (DEV/SVT/PRD). Writes to `GITHUB_OUTPUT`. |
| `generate-build-manifest.sh` | Writes `build-manifest.json` with api_image, web_image, build_tag, branch, sha |
| `publish-branch-tag.sh` | Re-tags images with `ENV-latest` (equivalent of `##vso[build.addbuildtag]` in Azure DevOps) |

## Image Tagging Convention

Single tag per build, auto-generated — mirrors existing Azure DevOps pattern:

```
YYYYMMDD_ENV.run_number
e.g.  20260616_DEV.42
      20260616_SVT.43
      20260616_PRD.44
```

An `ENV-latest` pointer is also applied for quick "what's running now" lookups.

### How the tag is generated (ci.yml `prepare` job)
```bash
case "$BRANCH" in
  main) ENV="PRD" ;;
  SVT)  ENV="SVT" ;;
  *)    ENV="DEV" ;;
esac
DATE=$(date +%Y%m%d)
BUILD_TAG="${DATE}_${ENV}.${GITHUB_RUN_NUMBER}"
```

`github.run_number` = auto-incrementing per workflow (equivalent of Azure DevOps `$(Rev:r)`).

### Full image reference example
```
konnexaacr.azurecr.io/konnexa-api:20260616_DEV.42
konnexaacr.azurecr.io/konnexa-api:DEV-latest
```

## CI → CD Handoff

CI uploads `build-manifest.json` as a GitHub Actions artifact (retention: 7 days).
CD downloads it via `dawidd6/action-download-artifact@v6` using the CI `run_id`.

```json
{
  "build_tag":  "20260616_DEV.42",
  "api_image":  "konnexaacr.azurecr.io/konnexa-api:20260616_DEV.42",
  "web_image":  "konnexaacr.azurecr.io/konnexa-web:20260616_DEV.42",
  "branch":     "DEV",
  "run_number": "42",
  "sha":        "a1b2c3d4..."
}
```

## Azure Authentication

OIDC (Workload Identity Federation) — no stored passwords or tokens.

Required secrets per GitHub Environment (`DEV`, `SVT`, `PRD`):

| Secret | Description |
|---|---|
| `AZURE_CLIENT_ID` | App registration / managed identity client ID |
| `AZURE_TENANT_ID` | Azure AD tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Subscription ID for this environment |

## Azure Resource Naming Convention

| Resource | Pattern | Example |
|---|---|---|
| Container Registry | `konnexaacr` | `konnexaacr.azurecr.io` |
| Container App | `{app-name}-{ENV}` | `konnexa-api-DEV` |
| Resource Group | `konnexa-rg-{ENV}` | `konnexa-rg-DEV` |

## Path Detection (PR Validate only)

Uses `dorny/paths-filter@v3`. PR validate runs lint+test only on changed folders.
CI always does a full rebuild — no path filtering on build.

## What Still Needs to Be Done

### Immediate (before pipelines can run)
- [x] **Commit konnexa `.github/workflows/`** — committed in `1f3914f`
- [x] **Create `DEV` and `SVT` branches** — both exist in `subhash16921/konnexa`
- [x] **Configure GitHub Environments** — `DEV`, `SVT`, `PRD` created via API on 2026-06-17
- [x] **Add Azure secrets** — `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` set in all three environments
- [x] **Set up Azure OIDC** — three App Registrations created with federated credentials (see below)
- [ ] **Revoke and regenerate GitHub PAT** — `ghp_D96D...` is embedded in git remote URL and was exposed; revoke at GitHub → Settings → Developer settings → Personal access tokens, then run: `git remote set-url origin https://subhash1692:<NEW_PAT>@github.com/subhash16921/konnexa.git`

### Sprint 4 code work — COMPLETE
- [x] `test_dialler.py` — 42 tests covering DNC, disposition codes, sessions, dashboard
- [x] Cursor pagination — keyset `?after=<cursor>&limit=N` on all 9 list endpoints
- [x] Rate limiting — SlowAPI `5/minute` on CSV upload, `20/minute` on session create

### Next: Terraform infrastructure (see `docs/infra-design.md`)
- [ ] Create `subhash16921/konnexa-infra` repo
- [ ] Set up GitHub Teams (`developers`, `platform-engineers`, `leads`) and repo access matrix
- [ ] Write bootstrap script (creates Terraform state storage accounts)
- [ ] Write Terraform modules in `shared-workflows/terraform/modules/`
- [ ] Write environment configs in `konnexa-infra/environments/dev|svt|prd/`
- [ ] Add `terraform.yml` GitHub Actions workflow (plan on PR, apply on merge)

### Deferred (not Sprint 4)
- Async SQLAlchemy (big structural migration)
- N+1 queries in `submit_disposition` (pre-optimize when APM shows it)
- PgBouncer connection pooling (with infra)

## Azure OIDC Setup (completed 2026-06-17)

### Subscriptions

| Name | Subscription ID | Environment |
|---|---|---|
| `AZ-SUB-KONNEXA-DEV` | `74e375ce-88a0-48ce-aac2-d804d22eb3f4` | DEV |
| `AZ-SUB-KONNEXA-SVT` | `f12dd743-3f61-4bdd-89ba-b8fc163af107` | SVT |
| `AZ-SUB-KONNEXA-PRD` | `88dfa5ae-acc2-4a89-be06-5040ea3d0cb5` | PRD |

### App Registrations (Azure AD — Default Directory)

| Name | Client ID | Federated Credential | RBAC |
|---|---|---|---|
| `AZ-SP-DEVOPS-KONNEXA-DEV` | `66a1ad34-0d1f-452d-bdb3-3cc0c81f16df` | `GH-ENV-DEV` → `repo:subhash16921/konnexa:environment:DEV` | Contributor on `AZ-SUB-KONNEXA-DEV` |
| `AZ-SP-DEVOPS-KONNEXA-SVT` | `0d72ff4a-6f39-4a97-ae2a-46f05d2c60c1` | `GH-ENV-SVT` → `repo:subhash16921/konnexa:environment:SVT` | Contributor on `AZ-SUB-KONNEXA-SVT` |
| `AZ-SP-DEVOPS-KONNEXA-PRD` | `dbb0f131-7750-4105-a8eb-6534741f3cc7` | `GH-ENV-PRD` → `repo:subhash16921/konnexa:environment:PRD` | Contributor on `AZ-SUB-KONNEXA-PRD` |

Tenant ID: `efe18c76-80c2-4042-8549-256cdeb9acf3`

### GitHub Environment Secrets (set in `subhash16921/konnexa`)

All three environments have `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` populated.

## Tool Notes

- `gh` CLI installed in devcontainer via `ghcr.io/devcontainers/features/github-cli:1`
- After container rebuild: run `gh auth login --with-token` with a new PAT to restore auth
- `shared-workflows` repo (`subhash16921/shared-workflows`) — all workflow templates and scripts already pushed
