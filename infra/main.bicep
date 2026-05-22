targetScope = 'resourceGroup'

// ── Parameters ───────────────────────────────────────────────────────────────

@description('Short environment label used in all resource names: prod, staging, dev')
@allowed(['prod', 'staging', 'dev'])
param environmentName string = 'prod'

@description('Azure region for all resources. Defaults to the resource group location.')
param location string = resourceGroup().location

@description('PostgreSQL flexible server administrator login')
param postgresAdminLogin string = 'kxadmin'

@secure()
@description('PostgreSQL flexible server administrator password (min 8 chars, mixed case + digit + symbol)')
param postgresAdminPassword string

@description('API container image. If empty, defaults to <acrLoginServer>/konnexa-api:latest after ACR is created.')
param apiImage string = ''

@description('Web container image. If empty, defaults to <acrLoginServer>/konnexa-web:latest after ACR is created.')
param webImage string = ''

// ── Naming ───────────────────────────────────────────────────────────────────
// Globally unique resources (ACR, Key Vault, PostgreSQL, Redis, Service Bus)
// get a short deterministic suffix derived from the resource group ID so that
// the same template can be deployed into different resource groups without
// naming collisions.

var suffix = take(uniqueString(resourceGroup().id), 8)
var prefix = 'kx-${environmentName}'

// ── Modules ──────────────────────────────────────────────────────────────────

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    location: location
    lawName: '${prefix}-law'
    appInsightsName: '${prefix}-ai'
  }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  params: {
    location: location
    identityName: '${prefix}-id'
  }
}

// ACR name: alphanumeric only, 5-50 chars, globally unique
module acr 'modules/containerRegistry.bicep' = {
  name: 'containerRegistry'
  params: {
    location: location
    registryName: 'kxacr${suffix}'
    acrPullPrincipalId: identity.outputs.principalId
  }
}

// Key Vault name: alphanumeric + hyphens, 3-24 chars, globally unique
module kv 'modules/keyVault.bicep' = {
  name: 'keyVault'
  params: {
    location: location
    keyVaultName: 'kxkv${suffix}'
    secretsUserPrincipalId: identity.outputs.principalId
  }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    location: location
    serverName: '${prefix}-pg-${suffix}'
    adminLogin: postgresAdminLogin
    adminPassword: postgresAdminPassword
    keyVaultName: kv.outputs.keyVaultName
  }
}

module redis 'modules/redis.bicep' = {
  name: 'redis'
  params: {
    location: location
    cacheName: '${prefix}-redis-${suffix}'
    keyVaultName: kv.outputs.keyVaultName
  }
}

module serviceBus 'modules/serviceBus.bicep' = {
  name: 'serviceBus'
  params: {
    location: location
    namespaceName: '${prefix}-sb-${suffix}'
    keyVaultName: kv.outputs.keyVaultName
  }
}

module containerApps 'modules/containerApps.bicep' = {
  name: 'containerApps'
  params: {
    location: location
    caeName: '${prefix}-cae'
    apiAppName: '${prefix}-api'
    webAppName: '${prefix}-web'
    apiImage: empty(apiImage) ? '${acr.outputs.loginServer}/konnexa-api:latest' : apiImage
    webImage: empty(webImage) ? '${acr.outputs.loginServer}/konnexa-web:latest' : webImage
    identityId: identity.outputs.identityId
    identityClientId: identity.outputs.clientId
    acrLoginServer: acr.outputs.loginServer
    logAnalyticsCustomerId: monitoring.outputs.workspaceCustomerId
    logAnalyticsSharedKey: monitoring.outputs.workspaceSharedKey
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    keyVaultUri: kv.outputs.keyVaultUri
    dbUrlSecretName: postgres.outputs.dbUrlSecretName
    redisUrlSecretName: redis.outputs.redisUrlSecretName
    sbConnectionStringSecretName: serviceBus.outputs.sbConnectionStringSecretName
    workflowQueueName: serviceBus.outputs.workflowQueueName
  }
}

// ── Outputs ──────────────────────────────────────────────────────────────────

output apiUrl string = containerApps.outputs.apiUrl
output webUrl string = containerApps.outputs.webUrl
output acrLoginServer string = acr.outputs.loginServer
output keyVaultName string = kv.outputs.keyVaultName
output postgresServer string = postgres.outputs.serverFqdn
