targetScope = 'subscription'

@description('Environment label: dev, svt, prd')
@allowed(['dev', 'svt', 'prd'])
param environmentName string

@description('Short application name used in all resource names')
param appName string = 'konnexa'

@description('Azure region for all resources')
param location string = 'centralindia'

var rgName = 'rg-${appName}-${environmentName}'

module rg 'modules/resourceGroup.bicep' = {
  name: 'resourceGroup'
  params: {
    rgName: rgName
    location: location
    tags: {
      environment: environmentName
      project: appName
    }
  }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  scope: resourceGroup(rgName)
  params: {
    location: location
    identityName: 'id-${appName}-${environmentName}'
  }
}

module kv 'modules/keyVault.bicep' = {
  name: 'keyVault'
  scope: resourceGroup(rgName)
  params: {
    location: location
    keyVaultName: 'kv-${appName}-${environmentName}'
    appIdentityPrincipalId: identity.outputs.principalId
  }
}

// ── Step 2 (ACR) and beyond will be added in subsequent feature branches ─────

output resourceGroupName string = rg.outputs.name
output keyVaultName string = kv.outputs.keyVaultName
output keyVaultUri string = kv.outputs.keyVaultUri
output identityName string = 'id-${appName}-${environmentName}'
output identityClientId string = identity.outputs.clientId
