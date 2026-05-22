param location string
param namespaceName string
param keyVaultName string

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

// Use the built-in root rule — scope it down in production with a dedicated policy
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
output workflowQueueName string = workflowQueue.name
output sbConnectionStringSecretName string = sbConnectionStringSecret.name
