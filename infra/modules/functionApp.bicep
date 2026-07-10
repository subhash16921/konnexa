// Azure Function App — background worker host for Konnexa.
//
// Triggers (defined in apps/functions/function_app.py):
//   handle_workflow      — konnexa-workflows queue  (org provisioning, etc.)
//   handle_dialler_retry — konnexa-dialler-retries  (scheduled call retries)
//
// Plan: Consumption Y1 (Linux). Pay-per-execution — near-zero cost for the
// current message volumes. Scale to zero between bursts.
//
// Auth: all Azure resources (Storage, Service Bus, Key Vault) use the shared
// app managed identity — no connection strings, SAS keys, or passwords.

param location string
param appName string
param environmentSuffix string

@description('Shared app UAMI — already holds SB Data Receiver + KV Secrets Officer + ACR Pull.')
param identityId string
param identityClientId string
param identityPrincipalId string

param keyVaultUri string

@description('Fully qualified Service Bus namespace FQDN, e.g. sbns-konnexa-dev.servicebus.windows.net')
param sbNamespaceFqdn string

param workflowQueueName string
param diallerQueueName string

@description('Redis host for the dialler retry trigger.')
param redisHost string
param redisPort int
param redisObjectId string

param appInsightsConnectionString string

@description('WEBSITE_RUN_FROM_PACKAGE URL of the currently deployed package. Must be threaded through every infra deploy — this template replaces the FULL appSettings list, and omitting the setting unloads all function code from the host (the org-provision/AI-notes outage of 2026-07-10). Empty = brand-new env, no package yet.')
param runFromPackageUrl string = ''

param tags object = {}

// ── Storage Account ───────────────────────────────────────────────────────────
// Required by the Functions host for trigger state, lease blobs, and queue
// coordination. Named without hyphens (storage account naming rule, max 24 chars).

var storageAccountName = 'st${replace(appName, '-', '')}fn${environmentSuffix}'

resource storage 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: storageAccountName
  location: location
  tags: tags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
  }
}

// ── Role assignments on Storage ───────────────────────────────────────────────
// Functions host needs Blob + Queue + Table access for internal coordination.

var storageBlobOwnerRoleId = 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
var storageQueueContributorRoleId = '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
var storageTableContributorRoleId = '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'

resource storageBlobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, identityPrincipalId, storageBlobOwnerRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobOwnerRoleId)
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource storageQueueRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, identityPrincipalId, storageQueueContributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageQueueContributorRoleId)
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource storageTableRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, identityPrincipalId, storageTableContributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageTableContributorRoleId)
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// ── Consumption Plan (Y1, Linux) ──────────────────────────────────────────────

resource plan 'Microsoft.Web/serverfarms@2023-01-01' = {
  name: 'asp-${appName}-fn-${environmentSuffix}'
  location: location
  tags: tags
  sku: { name: 'Y1', tier: 'Dynamic' }
  kind: 'linux'
  properties: {
    reserved: true // required for Linux
  }
}

// ── Function App ──────────────────────────────────────────────────────────────

resource functionApp 'Microsoft.Web/sites@2023-01-01' = {
  name: '${appName}-fn-${environmentSuffix}'
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    serverFarmId: plan.id
    reserved: true
    // Use the UAMI for resolving Key Vault secret references in app settings.
    keyVaultReferenceIdentity: identityId
    siteConfig: {
      linuxFxVersion: 'Python|3.12'
      appSettings: concat([
        // ── Functions runtime ─────────────────────────────────────────────────
        { name: 'FUNCTIONS_EXTENSION_VERSION', value: '~4' }
        { name: 'FUNCTIONS_WORKER_RUNTIME', value: 'python' }

        // ── Storage — passwordless via managed identity ────────────────────────
        // Functions host uses storage for trigger coordination and lease blobs.
        { name: 'AzureWebJobsStorage__accountName', value: storageAccountName }
        { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
        { name: 'AzureWebJobsStorage__clientId', value: identityClientId }

        // ── Service Bus — passwordless via managed identity ───────────────────
        // SAS auth is disabled on the namespace; MI is the only auth path.
        { name: 'AzureServiceBus__fullyQualifiedNamespace', value: sbNamespaceFqdn }
        { name: 'AzureServiceBus__credential', value: 'managedidentity' }
        { name: 'AzureServiceBus__clientId', value: identityClientId }

        // ── Queue names — referenced in function_app.py via %NAME% ────────────
        { name: 'WORKFLOW_QUEUE_NAME', value: workflowQueueName }
        { name: 'DIALLER_QUEUE_NAME', value: diallerQueueName }

        // ── Secrets — resolved from Key Vault at runtime ──────────────────────
        { name: 'DATABASE_URL', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/database-url/)' }
        { name: 'TWILIO_ACCOUNT_SID', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/twilio-account-sid/)' }
        { name: 'TWILIO_AUTH_TOKEN', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/twilio-auth-token/)' }
        // The shared Settings model fail-fasts in production when JWT_SECRET_KEY
        // is the placeholder — the worker imports app.core.config, so it needs
        // the secret even though it never mints a token (2026-07-10 outage #2:
        // every handle_workflow invocation died in Settings validation).
        { name: 'JWT_SECRET_KEY', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/jwt-secret-key/)' }
        // AI call-notes pipeline (ai_call_notes messages) executes IN THIS
        // WORKER, not the API container — it needs the provider keys too.
        { name: 'SARVAM_API_KEY', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/sarvam-api-key/)' }
        { name: 'DEEPGRAM_API_KEY', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/deepgram-api-key/)' }
        { name: 'ANTHROPIC_API_KEY', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/anthropic-api-key/)' }
        // Spend-alert email from the pipeline (email._send no-ops without it).
        { name: 'SMTP_PASSWORD', value: '@Microsoft.KeyVault(SecretUri=${keyVaultUri}secrets/zoho-smtp-password/)' }

        // ── Managed identity — needed by DefaultAzureCredential + KV writes ───
        { name: 'AZURE_CLIENT_ID', value: identityClientId }
        { name: 'AZURE_KEY_VAULT_URL', value: keyVaultUri }

        // ── Redis — passwordless via managed identity (dialler retry) ─────────
        { name: 'AZURE_REDIS_HOST', value: redisHost }
        { name: 'AZURE_REDIS_PORT', value: string(redisPort) }
        { name: 'AZURE_REDIS_OBJECT_ID', value: redisObjectId }

        // ── Observability ─────────────────────────────────────────────────────
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }

        // ── Deployment ────────────────────────────────────────────────────────
        // Remote Oryx build: Azure installs requirements.txt during zip deploy.
        { name: 'ENABLE_ORYX_BUILD', value: 'true' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'ENVIRONMENT', value: 'production' }
      ], empty(runFromPackageUrl) ? [] : [
        { name: 'WEBSITE_RUN_FROM_PACKAGE', value: runFromPackageUrl }
      ])
    }
  }
  dependsOn: [storageBlobRole, storageQueueRole, storageTableRole]
}

output functionAppName string = functionApp.name
output functionAppUrl string = 'https://${functionApp.properties.defaultHostName}'
