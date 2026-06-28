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

@description('Log Analytics workspace name.')
param lawName string = 'log-${appName}-${environmentSuffix}'

@description('Application Insights name.')
param appInsightsName string = 'appi-${appName}-${environmentSuffix}'

@description('PostgreSQL flexible server name — globally unique, lowercase.')
param pgServerName string = 'psql-${appName}-${environmentSuffix}'

@description('PostgreSQL administrator login.')
param pgAdminLogin string = 'konnexaadmin'

@secure()
@description('PostgreSQL administrator password — supplied at deploy time from Key Vault.')
param pgAdminPassword string

@description('Azure Cache for Redis name — globally unique.')
param redisName string = 'redis-${appName}-${environmentSuffix}'

@description('Service Bus namespace name — globally unique.')
param sbNamespaceName string = 'sbns-${appName}-${environmentSuffix}'

@description('Container App Environment name.')
param caeName string = 'cae-${appName}-${environmentSuffix}'

@description('API container app name — must match the deploy-api workflow.')
param apiAppName string = '${appName}-api'

@description('Web container app name — must match the deploy-web workflow.')
param webAppName string = '${appName}-web'

@description('Migration job name — must match the deploy-api workflow.')
param migrateJobName string = '${appName}-migrate'

@description('Initial API image — a placeholder; deploy-api swaps in the real image post-provision.')
param apiImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('Initial Web image — a placeholder; deploy-web swaps in the real image post-provision.')
param webImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

@description('Email address for alert notifications (override per env: use a DL / pager in prod).')
param alertEmail string = 'subhash1692@gmail.com'

@description('Enable Microsoft Defender for Containers (ACR scanning) and OSS Databases (Postgres). Adds per-image scan cost. Default off for DEV; enable for SVT/PRD.')
param enableDefender bool = false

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
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    // Purge protection is irreversible — keep DEV tear-down-able, protect SVT/PRD.
    enablePurgeProtection: environmentSuffix != 'dev'
    softDeleteRetentionInDays: environmentSuffix == 'prd' ? 90 : (environmentSuffix == 'svt' ? 30 : 7)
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
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    tags: defaultTags
  }
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [rg]
  params: {
    location: location
    lawName: lawName
    appInsightsName: appInsightsName
  }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [kv]
  params: {
    location: location
    serverName: pgServerName
    keyVaultName: keyVaultName
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    adminLogin: pgAdminLogin
    adminPassword: pgAdminPassword
  }
}

module redis 'modules/redis.bicep' = {
  name: 'redis-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [kv]
  params: {
    location: location
    cacheName: redisName
    keyVaultName: keyVaultName
    appIdentityPrincipalId: identity.outputs.principalId
  }
}

module serviceBus 'modules/serviceBus.bicep' = {
  name: 'servicebus-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  dependsOn: [kv]
  params: {
    location: location
    namespaceName: sbNamespaceName
    keyVaultName: keyVaultName
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    appIdentityPrincipalId: identity.outputs.principalId
  }
}

module containerApps 'modules/containerApps.bicep' = {
  name: 'containerapps-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  params: {
    location: location
    caeName: caeName
    apiAppName: apiAppName
    webAppName: webAppName
    migrateJobName: migrateJobName
    apiImage: apiImage
    webImage: webImage
    identityId: identity.outputs.identityId
    identityClientId: identity.outputs.clientId
    acrLoginServer: acr.outputs.loginServer
    logAnalyticsCustomerId: monitoring.outputs.workspaceCustomerId
    logAnalyticsSharedKey: monitoring.outputs.workspaceSharedKey
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    keyVaultUri: kv.outputs.keyVaultUri
    dbUrlSecretName: postgres.outputs.dbUrlSecretName
    pgHost: postgres.outputs.serverFqdn
    pgUser: identity.outputs.name
    pgDatabase: postgres.outputs.databaseName
    redisUrlSecretName: redis.outputs.redisUrlSecretName
    redisHost: redis.outputs.hostName
    redisPort: redis.outputs.port
    redisObjectId: identity.outputs.principalId
    sbConnectionStringSecretName: serviceBus.outputs.sbConnectionStringSecretName
    sbNamespaceFqdn: serviceBus.outputs.namespaceFqdn
    workflowQueueName: serviceBus.outputs.workflowQueueName
  }
}

// Defender for Containers → scans images in ACR on push + weekly rescan (works on Basic SKU).
// Defender for OSS Databases → covers Postgres Flexible Server threat detection.
// Both are subscription-scoped Microsoft.Security/pricings resources.
// Enabled for SVT/PRD via the enableDefender param; kept off for DEV to avoid per-scan cost.
resource defenderContainers 'Microsoft.Security/pricings@2023-01-01' = if (enableDefender) {
  name: 'Containers'
  properties: { pricingTier: 'Standard' }
}

resource defenderOssDb 'Microsoft.Security/pricings@2023-01-01' = if (enableDefender) {
  name: 'OpenSourceRelationalDatabases'
  properties: { pricingTier: 'Standard' }
}

module alerts 'modules/alerts.bicep' = {
  name: 'alerts-${appName}-${environmentSuffix}'
  scope: resourceGroup(resourceGroupName)
  params: {
    location: location
    env: environmentSuffix
    alertEmail: alertEmail
    appInsightsId: monitoring.outputs.appInsightsId
    pgServerName: pgServerName
    sbNamespaceName: sbNamespaceName
    apiHealthUrl: '${containerApps.outputs.apiUrl}/healthz'
  }
}

output resourceGroupName string = rg.outputs.name
output keyVaultName string = kv.outputs.keyVaultName
output keyVaultUri string = kv.outputs.keyVaultUri
output identityName string = identity.outputs.name
output identityClientId string = identity.outputs.clientId
output acrLoginServer string = acr.outputs.loginServer
output acrName string = acr.outputs.registryName
output apiUrl string = containerApps.outputs.apiUrl
output webUrl string = containerApps.outputs.webUrl
output caeName string = containerApps.outputs.caeName
