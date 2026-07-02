# Web Deployment

This app is built and deployed via the Konnexa CI/CD pipeline:

- **CI** builds a container image and pushes it to ACR (`konnexaacr<env>`).
- **CD** deploys it to the `konnexa-web` Azure Container App, pulling from ACR
  via the managed identity (AcrPull).

Changes under `apps/web/**` trigger a Web build on merge to DEV/SVT/main.
