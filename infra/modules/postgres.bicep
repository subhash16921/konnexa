param location string
param serverName string
param keyVaultName string
param databaseName string = 'konnexa'

@description('PostgreSQL administrator login name')
param adminLogin string

@secure()
@description('PostgreSQL administrator password')
param adminPassword string

@description('Object (principal) id of the app managed identity — added as an Entra admin for passwordless auth')
param appIdentityPrincipalId string

@description('Name of the app managed identity — the Entra login/username the app connects with')
param appIdentityName string

@description('Compute tier: Burstable, GeneralPurpose, or MemoryOptimized')
param tier string = 'Burstable'

@description('Compute SKU — B1ms is the smallest burstable option')
param skuName string = 'Standard_B1ms'

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: serverName
  location: location
  sku: { name: skuName, tier: tier }
  properties: {
    administratorLogin: adminLogin
    administratorLoginPassword: adminPassword
    version: '16'
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    authConfig: {
      // Passwordless: enable Microsoft Entra auth. Password auth stays enabled as
      // a transition fallback (the database-url secret still works).
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Enabled'
      tenantId: tenant().tenantId
    }
  }
}

// Add the app managed identity as an Entra administrator so it can authenticate
// with a token instead of a password. The resource name is the principal's object id.
resource aadAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2023-12-01-preview' = {
  parent: server
  name: appIdentityPrincipalId
  properties: {
    principalType: 'ServicePrincipal'
    principalName: appIdentityName
    tenantId: tenant().tenantId
  }
}

// Azure PostgreSQL blocks CREATE EXTENSION unless the extension is allow-listed
// at the server level. The initial migration creates "pgcrypto", so it must be
// listed here (uppercase, comma-separated for multiple). azure.extensions is a
// dynamic parameter — no server restart required.
resource extensionsAllowList 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2023-12-01-preview' = {
  parent: server
  name: 'azure.extensions'
  properties: {
    value: 'PGCRYPTO'
    source: 'user-override'
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: server
  name: databaseName
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// Allow all Azure-internal traffic (0.0.0.0 / 0.0.0.0 is the Azure services sentinel)
resource allowAzureServices 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: server
  name: 'allow-azure-services'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

// Store the full psycopg connection string in Key Vault
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource dbUrlSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'database-url'
  properties: {
    value: 'postgresql+psycopg://${adminLogin}:${adminPassword}@${server.properties.fullyQualifiedDomainName}:5432/${databaseName}'
  }
}

output serverFqdn string = server.properties.fullyQualifiedDomainName
output databaseName string = databaseName
output dbUrlSecretName string = dbUrlSecret.name
