targetScope = 'subscription'

@allowed([
  'dev'
  'svt'
  'prd'
])
param environmentSuffix string = 'dev'

@description('Azure region for all resources.')
param location string = 'centralindia'

@description('Lowercase application key used for resource naming.')
param appName string = 'konnexa'

@description('Resource group name following rg-<app>-<env> convention.')
param resourceGroupName string = 'rg-${appName}-${environmentSuffix}'

@description('Managed identity name following id-<app>-<env> convention.')
param identityName string = 'id-${appName}-${environmentSuffix}'

@description('Key Vault name following kv-<app>-<env> convention.')
param keyVaultName string = 'kv-${appName}-${environmentSuffix}'

@description('Container Registry name — alphanumeric only, no hyphens (ACR naming rule).')
param registryName string = '${appName}acr${environmentSuffix}'

var defaultTags = {
  environment: environmentSuffix
  project: appName
}

module rg 'modules/resourceGroup.bicep' = {
  name: 'rg-${appName}-${environmentSuffix}'
  params: {
    rgName: resourceGroupName
    location: location
    tags: defaultTags
  }
}

module identity 'modules/identity.bicep' = {
  name: 'id-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [rg]
  params: {
    location: location
    identityName: identityName
    tags: defaultTags
  }
}

module kv 'modules/keyVault.bicep' = {
  name: 'kv-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [rg]
  params: {
    location: location
    keyVaultName: keyVaultName
    appIdentityPrincipalId: identity.outputs.principalId
    tags: defaultTags
  }
}

module acr 'modules/containerRegistry.bicep' = {
  name: 'acr-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [rg]
  params: {
    location: location
    registryName: registryName
    acrPullPrincipalId: identity.outputs.principalId
    tags: defaultTags
  }
}

// ── Step 3 (Container Apps) and beyond will be added in subsequent feature branches ─────

output resourceGroupName string = rg.outputs.name
output keyVaultName string = kv.outputs.keyVaultName
output keyVaultUri string = kv.outputs.keyVaultUri
output identityName string = identity.outputs.name
output identityClientId string = identity.outputs.clientId
output acrLoginServer string = acr.outputs.loginServer
output acrName string = acr.outputs.registryName
