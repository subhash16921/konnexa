param location string
param cacheName string
param keyVaultName string

@description('Redis SKU: Basic, Standard, or Premium')
param skuName string = 'Basic'

@description('Redis family: C (Basic/Standard) or P (Premium)')
param skuFamily string = 'C'

@description('Cache size: 0 = 250 MB, 1 = 1 GB, 2 = 6 GB, etc.')
param skuCapacity int = 0

resource redis 'Microsoft.Cache/redis@2024-03-01' = {
  name: cacheName
  location: location
  properties: {
    sku: { name: skuName, family: skuFamily, capacity: skuCapacity }
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
    redisConfiguration: {
      'maxmemory-policy': 'allkeys-lru'
    }
  }
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

// rediss:// scheme for TLS; port 6380 is the SSL port
resource redisUrlSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'redis-url'
  properties: {
    value: 'rediss://:${redis.listKeys().primaryKey}@${redis.properties.hostName}:6380/0'
  }
}

output hostName string = redis.properties.hostName
output redisUrlSecretName string = redisUrlSecret.name
