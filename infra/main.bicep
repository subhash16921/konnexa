targetScope = 'resourceGroup'

// Resource group is created out-of-band once per environment before the first deploy:
//   az group create -n rg-konnexa-<env> -l centralindia --tags environment=<env> project=konnexa
// Microsoft Defender (subscription-scoped) lives in infra/defender.bicep — deploy separately for SVT/PRD.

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

@description('Managed identity name following id-<app>-<env> convention.')
param identityName string = 'id-${appName}-${environmentSuffix}'

@description('Identity used only by the migration job, registered as the Postgres Entra Admin. Kept separate from the app runtime identity so the API never runs with admin-equivalent DB rights.')
param pgAdminIdentityName string = 'id-${appName}-pgadmin-${environmentSuffix}'

@description('Separate managed identity for the web container app — least-privilege: AcrPull only, no Key Vault or Service Bus access.')
param webIdentityName string = 'id-${appName}-web-${environmentSuffix}'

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

@description('Custom domain for the web container app, e.g. app.getkonnexa.com. Leave empty to use the default *.azurecontainerapps.io FQDN.')
param webCustomDomain string = ''

@description('Custom domain for the API container app, e.g. api.getkonnexa.com. Leave empty to use the default *.azurecontainerapps.io FQDN.')
param apiCustomDomain string = ''

@description('GitHub repo URL for the website SWA (monorepo). e.g. https://github.com/subhash16921/konnexa')
param websiteRepoUrl string = 'https://github.com/subhash16921/konnexa'

@description('Branch the website SWA watches. Matches the environment branch (DEV/SVT/main).')
param websiteBranch string

@secure()
@description('GitHub PAT for the SWA deployment. Passed from Key Vault via parameters.<env>.bicepparam.')
param githubToken string

@description('Custom domain for the marketing website. Set only for PRD (getkonnexa.com). Leave empty for dev/svt.')
param websiteCustomDomain string = ''

var defaultTags = {
  environment: environmentSuffix
  project: appName
}

module identity 'modules/identity.bicep' = {
  name: 'id-${appName}-${environmentSuffix}'
  params: {
    location: location
    identityName: identityName
    tags: defaultTags
  }
}

// Separate identity for the migration job. Registered as the Postgres Entra Admin
// (out-of-band, see postgres.bicep) so it can run DDL. The app runtime identity
// above is registered as a regular, non-admin Entra role instead — least privilege.
module pgAdminIdentity 'modules/identity.bicep' = {
  name: 'id-${appName}-pgadmin-${environmentSuffix}'
  params: {
    location: location
    identityName: pgAdminIdentityName
    tags: defaultTags
  }
}

// Separate identity for the web container app — AcrPull only. Web has no KV secrets,
// no Service Bus access, no Postgres access. Isolates blast radius from the API identity.
module webIdentity 'modules/identity.bicep' = {
  name: 'id-${appName}-web-${environmentSuffix}'
  params: {
    location: location
    identityName: webIdentityName
    tags: defaultTags
  }
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring-${appName}-${environmentSuffix}'
  params: {
    location: location
    lawName: lawName
    appInsightsName: appInsightsName
  }
}

module kv 'modules/keyVault.bicep' = {
  name: 'kv-${appName}-${environmentSuffix}'
  params: {
    location: location
    keyVaultName: keyVaultName
    appIdentityPrincipalId: identity.outputs.principalId
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    // Purge protection is irreversible — keep DEV tear-down-able, protect SVT/PRD.
    enablePurgeProtection: environmentSuffix != 'dev'
    tags: defaultTags
  }
}

module acr 'modules/containerRegistry.bicep' = {
  name: 'acr-${appName}-${environmentSuffix}'
  params: {
    location: location
    registryName: registryName
    acrPullPrincipalId: identity.outputs.principalId
    webIdentityPrincipalId: webIdentity.outputs.principalId
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    tags: defaultTags
  }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres-${appName}-${environmentSuffix}'
  dependsOn: [kv]
  params: {
    location: location
    serverName: pgServerName
    keyVaultName: keyVaultName
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    adminLogin: pgAdminLogin
    adminPassword: pgAdminPassword
    environmentSuffix: environmentSuffix
  }
}

module redis 'modules/redis.bicep' = {
  name: 'redis-${appName}-${environmentSuffix}'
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
  params: {
    location: location
    namespaceName: sbNamespaceName
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    appIdentityPrincipalId: identity.outputs.principalId
  }
}

module containerApps 'modules/containerApps.bicep' = {
  name: 'containerapps-${appName}-${environmentSuffix}'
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
    webIdentityId: webIdentity.outputs.identityId
    webIdentityClientId: webIdentity.outputs.clientId
    pgAdminIdentityId: pgAdminIdentity.outputs.identityId
    pgAdminIdentityClientId: pgAdminIdentity.outputs.clientId
    pgAdminName: pgAdminIdentity.outputs.name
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
    sbNamespaceFqdn: serviceBus.outputs.namespaceFqdn
    workflowQueueName: serviceBus.outputs.workflowQueueName
    environmentSuffix: environmentSuffix
    webCustomDomain: webCustomDomain
    apiCustomDomain: apiCustomDomain
  }
}

module functionApp 'modules/functionApp.bicep' = {
  name: 'functionapp-${appName}-${environmentSuffix}'
  params: {
    location: location
    appName: appName
    environmentSuffix: environmentSuffix
    identityId: identity.outputs.identityId
    identityClientId: identity.outputs.clientId
    identityPrincipalId: identity.outputs.principalId
    keyVaultUri: kv.outputs.keyVaultUri
    sbNamespaceFqdn: serviceBus.outputs.namespaceFqdn
    workflowQueueName: serviceBus.outputs.workflowQueueName
    diallerQueueName: serviceBus.outputs.diallerQueueName
    redisHost: redis.outputs.hostName
    redisPort: redis.outputs.port
    redisObjectId: identity.outputs.principalId
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    tags: defaultTags
  }
}

module website 'modules/website.bicep' = {
  name: 'website-${appName}-${environmentSuffix}'
  params: {
    location: 'eastasia' // SWA not available in centralindia
    swaName: 'swa-${appName}-website-${environmentSuffix}'
    repositoryUrl: websiteRepoUrl
    branch: websiteBranch
    githubToken: githubToken
    customDomain: websiteCustomDomain
    tags: defaultTags
  }
}

module alerts 'modules/alerts.bicep' = {
  name: 'alerts-${appName}-${environmentSuffix}'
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

output keyVaultName string = kv.outputs.keyVaultName
output keyVaultUri string = kv.outputs.keyVaultUri
output identityName string = identity.outputs.name
output identityClientId string = identity.outputs.clientId
output acrLoginServer string = acr.outputs.loginServer
output acrName string = acr.outputs.registryName
output apiUrl string = containerApps.outputs.apiUrl
output webUrl string = containerApps.outputs.webUrl
output caeName string = containerApps.outputs.caeName
output websiteUrl string = website.outputs.defaultHostname
output functionAppName string = functionApp.outputs.functionAppName
