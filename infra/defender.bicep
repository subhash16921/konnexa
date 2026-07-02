targetScope = 'subscription'

// Microsoft Defender — subscription-scoped pricing resources.
// Kept separate from main.bicep so the main infra deploy runs at resource-group scope
// (Contributor scoped to RG, not subscription).
//
// Run once per environment when Defender is required (SVT/PRD):
//   az deployment sub create \
//     --name "defender-<env>-$(date -u +%Y%m%d)" \
//     --location centralindia \
//     --template-file infra/defender.bicep \
//     --parameters environmentSuffix=svt
//
// The deploy SP needs Microsoft.Security/pricings/write at subscription scope for this file only.
// That permission is deliberately NOT in the Konnexa Infra Deployer custom role — run this
// as a one-off by a human operator with Owner/Security Admin on the subscription.

@allowed(['svt', 'prd'])
param environmentSuffix string

// Defender for Containers → scans images in ACR on push + weekly rescan (Basic SKU supported).
resource defenderContainers 'Microsoft.Security/pricings@2023-01-01' = {
  name: 'Containers'
  properties: { pricingTier: 'Standard' }
}

// Defender for OSS Databases → threat detection for Postgres Flexible Server.
resource defenderOssDb 'Microsoft.Security/pricings@2023-01-01' = {
  name: 'OpenSourceRelationalDatabases'
  properties: { pricingTier: 'Standard' }
}
