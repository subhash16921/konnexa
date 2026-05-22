# Azure Deployment Notes

## Services

- Azure Container Apps environment
- Container app: `konnexa-api`
- Container app: `konnexa-web`
- Azure Database for PostgreSQL flexible server
- Azure Managed Redis
- Azure Service Bus namespace and workflow queue
- Azure Key Vault
- Application Insights

## Runtime configuration

API secrets and connection strings should be stored in Key Vault and exposed to Container Apps through secret references:

- `DATABASE_URL`
- `REDIS_URL`
- `AZURE_SERVICE_BUS_CONNECTION_STRING`
- `AZURE_SERVICE_BUS_WORKFLOW_QUEUE`
- `APPLICATIONINSIGHTS_CONNECTION_STRING`

Web configuration:

- `NEXT_PUBLIC_API_URL`

## Release sequence

1. Build and push API and web container images.
2. Run Alembic migrations against PostgreSQL.
3. Deploy or update Container Apps revisions.
4. Verify `/healthz` on the API.
5. Verify the web app can reach `/v1` API endpoints.

