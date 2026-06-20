# API Deployment

This service is built and deployed via the Konnexa CI/CD pipeline:

- **CI** builds a container image and pushes it to ACR (`konnexaacr<env>`).
- **CD** deploys it to the `konnexa-api` Azure Container App, pulling from ACR
  via the managed identity (AcrPull). Secrets (DB / Redis / Service Bus) are
  resolved from Key Vault at runtime.

Changes under `apps/api/**` trigger an API build on merge to DEV/SVT/main.

The API listens on port 8000 and exposes `/healthz` for Container Apps probes.

Database schema is applied by the `konnexa-migrate` Container Apps Job
(`alembic upgrade head`), which CD runs with the freshly built image before the
API container is updated.
