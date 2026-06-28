param location string
param namespaceName string
param keyVaultName string
param appIdentityPrincipalId string

@description('Name of the workflow queue — must match AZURE_SERVICE_BUS_WORKFLOW_QUEUE in the API config')
param workflowQueueName string = 'konnexa-workflows'

resource sbNamespace 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: namespaceName
  location: location
  sku: { name: 'Standard', tier: 'Standard' }
  properties: {}
}

resource workflowQueue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: sbNamespace
  name: workflowQueueName
  properties: {
    maxSizeInMegabytes: 1024
    defaultMessageTimeToLive: 'P14D'
    deadLetteringOnMessageExpiration: true
    maxDeliveryCount: 5
    lockDuration: 'PT1M'
  }
}

// Passwordless: grant the app identity Send + Receive over the namespace via RBAC
// (replaces the root SAS key). Least-privilege per role; the single shared identity
// both sends (API) and receives (worker).
var dataSenderRoleId = '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
var dataReceiverRoleId = '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'

resource sbSenderRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: sbNamespace
  name: guid(sbNamespace.id, appIdentityPrincipalId, dataSenderRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', dataSenderRoleId)
    principalId: appIdentityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource sbReceiverRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: sbNamespace
  name: guid(sbNamespace.id, appIdentityPrincipalId, dataReceiverRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', dataReceiverRoleId)
    principalId: appIdentityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// Kept as a fallback during the passwordless transition; the app prefers the
// namespace FQDN + managed identity when configured.
resource rootKey 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' existing = {
  parent: sbNamespace
  name: 'RootManageSharedAccessKey'
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource sbConnectionStringSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'servicebus-connection-string'
  properties: {
    value: rootKey.listKeys().primaryConnectionString
  }
}

output namespaceName string = sbNamespace.name
output namespaceFqdn string = '${sbNamespace.name}.servicebus.windows.net'
output workflowQueueName string = workflowQueue.name
output sbConnectionStringSecretName string = sbConnectionStringSecret.name
