targetScope = 'subscription'

// ── Parameters ───────────────────────────────────────────────────────────────

@description('Environment label: dev, svt, prd')
@allowed(['dev', 'svt', 'prd'])
param environmentName string

@description('Azure region for all resources')
param location string = 'centralindia'

// ── Naming ───────────────────────────────────────────────────────────────────

var prefix = 'kx-${environmentName}'
var rgName = 'AZ-RG-KONNEXA-${toUpper(environmentName)}'

// Suffix for globally unique resource names (ACR, Key Vault etc.)
// Derived from subscription + env so it is stable across deployments
var suffix = take(uniqueString(subscription().id, environmentName), 8)

// ── Resource Group ────────────────────────────────────────────────────────────

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: rgName
  location: location
  tags: {
    environment: environmentName
    project: 'konnexa'
  }
}

// ── Managed Identity ──────────────────────────────────────────────────────────

module identity 'modules/identity.bicep' = {
  name: 'identity'
  scope: rg
  params: {
    location: location
    identityName: '${prefix}-id'
  }
}

// ── Key Vault ─────────────────────────────────────────────────────────────────

module kv 'modules/keyVault.bicep' = {
  name: 'keyVault'
  scope: rg
  params: {
    location: location
    keyVaultName: 'kxkv${suffix}'
    appIdentityPrincipalId: identity.outputs.principalId
  }
}

// ── Step 2 (ACR) and beyond will be added in subsequent feature branches ─────

// ── Outputs ───────────────────────────────────────────────────────────────────

output resourceGroupName string = rg.name
output keyVaultName string = kv.outputs.keyVaultName
output keyVaultUri string = kv.outputs.keyVaultUri
output identityName string = '${prefix}-id'
output identityClientId string = identity.outputs.clientId
