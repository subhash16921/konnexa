# Azure Infrastructure — Konnexa

All infrastructure is defined as Bicep in `infra/`. One `main.bicep` entry point orchestrates eight modules.

## Resources provisioned

| Resource | Module | Name pattern |
|---|---|---|
| Log Analytics Workspace | `monitoring.bicep` | `kx-{env}-law` |
| Application Insights | `monitoring.bicep` | `kx-{env}-ai` |
| User-assigned Managed Identity | `identity.bicep` | `kx-{env}-id` |
| Azure Container Registry | `containerRegistry.bicep` | `kxacr{suffix}` |
| Key Vault | `keyVault.bicep` | `kxkv{suffix}` |
| PostgreSQL Flexible Server (v16, B1ms) | `postgres.bicep` | `kx-{env}-pg-{suffix}` |
| Azure Cache for Redis (Basic C0) | `redis.bicep` | `kx-{env}-redis-{suffix}` |
| Service Bus Namespace (Standard) | `serviceBus.bicep` | `kx-{env}-sb-{suffix}` |
| Service Bus Queue | `serviceBus.bicep` | `konnexa-workflows` |
| Container Apps Environment | `containerApps.bicep` | `kx-{env}-cae` |
| Container App — API | `containerApps.bicep` | `kx-{env}-api` |
| Container App — Web | `containerApps.bicep` | `kx-{env}-web` |

`{suffix}` is an 8-character deterministic hash of the resource group ID, ensuring globally unique names across environments and resource groups.

## Secrets and identity model

- All sensitive connection strings (database URL, Redis URL, Service Bus connection string) are written to Key Vault by the Bicep modules at deployment time.
- The managed identity is granted **Key Vault Secrets User** and **AcrPull** roles.
- Container Apps resolve Key Vault secrets at runtime using the managed identity — no credentials are stored in the container configuration.

## Prerequisites

```bash
az extension add --name containerapp --upgrade
az provider register --namespace Microsoft.App
az provider register --namespace Microsoft.OperationalInsights
```

## First deployment

```bash
# 1. Create resource group
az group create --name rg-konnexa-prod --location eastus

# 2. Deploy infrastructure (Bicep will create ACR and all supporting services)
az deployment group create \
  --resource-group rg-konnexa-prod \
  --template-file infra/main.bicep \
  --parameters infra/main.bicepparam \
  --parameters postgresAdminPassword="$POSTGRES_PASSWORD"

# 3. Capture outputs
ACR=$(az deployment group show \
  --resource-group rg-konnexa-prod \
  --name main \
  --query properties.outputs.acrLoginServer.value -o tsv)

# 4. Authenticate Docker to ACR
az acr login --name "$ACR"

# 5. Build and push images
docker build -t "$ACR/konnexa-api:latest" apps/api/
docker push "$ACR/konnexa-api:latest"

docker build -t "$ACR/konnexa-web:latest" apps/web/
docker push "$ACR/konnexa-web:latest"

# 6. Re-deploy to pick up the pushed images (or the apps already default to :latest)
#    Only required if you changed apiImage / webImage in main.bicepparam
az deployment group create \
  --resource-group rg-konnexa-prod \
  --template-file infra/main.bicep \
  --parameters infra/main.bicepparam \
  --parameters postgresAdminPassword="$POSTGRES_PASSWORD"
```

## Run database migrations

Migrations must run against the PostgreSQL server. The simplest approach from a Codespace or CI runner:

```bash
PG_FQDN=$(az deployment group show \
  --resource-group rg-konnexa-prod \
  --name main \
  --query properties.outputs.postgresServer.value -o tsv)

export DATABASE_URL="postgresql+psycopg://kxadmin:${POSTGRES_PASSWORD}@${PG_FQDN}:5432/konnexa"

cd apps/api
alembic upgrade head
```

Alternatively, run migrations as a Container App Job triggered before each release.

## Subsequent deployments (image update only)

```bash
# Build, push, then force a new revision
docker build -t "$ACR/konnexa-api:$(git rev-parse --short HEAD)" apps/api/
docker push "$ACR/konnexa-api:$(git rev-parse --short HEAD)"

az containerapp update \
  --name kx-prod-api \
  --resource-group rg-konnexa-prod \
  --image "$ACR/konnexa-api:$(git rev-parse --short HEAD)"
```

## Release checklist

1. `az deployment group create` — infrastructure is converged (idempotent).
2. `alembic upgrade head` — schema is up to date.
3. `az containerapp update --image …` — new revision is live.
4. `curl https://<apiUrl>/healthz` — health check returns `{"status":"ok"}`.
5. Open `<webUrl>` — verify the web app loads and can reach the API.

## Scaling

The Container Apps default to 1–3 replicas scaling on HTTP concurrency (50 concurrent requests per replica). Adjust `minReplicas` / `maxReplicas` in `containerApps.bicep` for your expected load.

## Cost profile (approximate, East US, 2026)

| Resource | SKU | ~USD/month |
|---|---|---|
| PostgreSQL | B1ms, 32 GB | ~$30 |
| Redis | Basic C0 (250 MB) | ~$16 |
| Service Bus | Standard | ~$10 |
| Container Apps (API + Web) | 1 replica each, 0.5 vCPU / 1 GB | ~$25 |
| ACR | Basic | ~$5 |
| Key Vault | Standard | ~$1 |
| Log Analytics | Pay-as-you-go, 30-day retention | ~$5 |
| **Total** | | **~$92/month** |

Upgrade PostgreSQL to `GeneralPurpose` and Redis to `Standard` for production workloads requiring HA.
