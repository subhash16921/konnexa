// Shared Key Vault — master copy of org-wide credentials that are not
// environment-specific (Zoho mail app passwords, GitHub PAT, Twilio master
// account credentials, domain registrar details).
//
// Runtime isolation rule: applications never read from this vault. Each
// environment's apps read only their own kv-konnexa-<env> via managed
// identity; org-wide values are copied into the per-env vaults when set or
// rotated. This vault exists so the authoritative copy survives any
// environment teardown and rotation happens from one place.
//
// RBAC authorization mode: Contributor on the RG can manage the vault
// resource but cannot read secret values — data-plane access requires an
// explicit Key Vault RBAC role assignment by an Owner.

param location string = resourceGroup().location

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-konnexa-shared'
  location: location
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
  }
}

output vaultUri string = vault.properties.vaultUri
