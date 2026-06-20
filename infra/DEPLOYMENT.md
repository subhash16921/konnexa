# Infrastructure Deployment

All Azure resources are defined in `main.bicep` (subscription-scoped) and
deployed via the CI/CD pipeline:

- **CI** compiles `main.bicep` to ARM JSON and uploads it as the `infra-artifact`.
- **CD** runs `az deployment sub create` against the target environment, reading
  the Postgres admin password from Key Vault at deploy time.

Modules: resource group, managed identity, Key Vault, ACR, Log Analytics +
App Insights, PostgreSQL, Azure Managed Redis, Service Bus, and Container Apps.

Changes under `infra/**` trigger an infra build + deploy on merge to DEV/SVT/main.
