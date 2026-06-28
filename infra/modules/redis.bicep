param location string
param cacheName string
param keyVaultName string
param appIdentityPrincipalId string

@description('Azure Managed Redis SKU. Balanced_B0 is the smallest/cheapest entry tier.')
param skuName string = 'Balanced_B0'

// Azure Managed Redis (the successor to the retiring Azure Cache for Redis).
resource redis 'Microsoft.Cache/redisEnterprise@2024-09-01-preview' = {
  name: cacheName
  location: location
  sku: {
    name: skuName
  }
}

// A single 'default' database — EnterpriseCluster policy exposes a single
// non-clustered endpoint that works with standard (non-cluster-aware) clients.
resource redisDb 'Microsoft.Cache/redisEnterprise/databases@2024-09-01-preview' = {
  parent: redis
  name: 'default'
  properties: {
    clientProtocol: 'Encrypted'
    port: 10000
    clusteringPolicy: 'EnterpriseCluster'
    evictionPolicy: 'AllKeysLRU'
  }
}

// Passwordless: grant the app identity data access via Microsoft Entra (the
// built-in 'default' access policy = full data access). The access key URL is
// kept in Key Vault as a transition fallback.
resource redisAccessPolicy 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2024-09-01-preview' = {
  parent: redisDb
  name: 'midefault'
  properties: {
    accessPolicyName: 'default'
    user: {
      objectId: appIdentityPrincipalId
    }
  }
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

// rediss:// for TLS; Azure Managed Redis uses port 10000.
resource redisUrlSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'redis-url'
  properties: {
    value: 'rediss://:${redisDb.listKeys().primaryKey}@${redis.properties.hostName}:10000'
  }
}

output hostName string = redis.properties.hostName
output port int = redisDb.properties.port
output redisUrlSecretName string = redisUrlSecret.name
